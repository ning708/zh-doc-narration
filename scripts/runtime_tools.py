"""Portable defaults and an offline, project-independent dependency inventory."""
import importlib.util
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

def hub():
    home=Path(os.getenv('XDG_CACHE_HOME') or Path.home()/'.cache')/'huggingface'
    cache=Path(os.getenv('HF_HOME') or home)/'hub'
    return Path(os.getenv('HF_HUB_CACHE') or os.getenv('HUGGINGFACE_HUB_CACHE') or cache).expanduser()

MODELS = {
    "demucs": ("adefossez/HTDemucs", ("955717e8.safetensors",)),
    "whisper": ("Systran/faster-whisper-medium", ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")),
}


def model_at(kind, snapshot):
    root = Path(snapshot).expanduser()
    _, files = MODELS[kind]
    if all((root/f).is_file() and (root/f).stat().st_size>0 for f in files):
        return (root/files[0] if kind=="demucs" else root).resolve()


def local_model(kind):
    repo, _ = MODELS[kind]
    repo_cache = hub()/("models--"+repo.replace("/", "--"))
    ref = repo_cache/"refs/main"
    candidates = []
    if ref.is_file():
        revision = ref.read_text(encoding="utf-8").strip()
        candidates.append(repo_cache/"snapshots"/revision)
    candidates.extend(sorted((repo_cache/"snapshots").glob("*"), reverse=True))
    for candidate in candidates:
        result = model_at(kind, candidate)
        if result:
            return result


def render_ffmpeg(explicit=None):
    """One tested encoder selection for checks, rendering, opening reels and comparisons."""
    chosen = explicit or os.getenv("ZH_DOC_FFMPEG")
    candidates = [chosen] if chosen else [shutil.which("ffmpeg")]
    def usable(binary):
        if not binary:return False
        try:
            filters = subprocess.check_output([binary, "-hide_banner", "-filters"], text=True, errors="replace")
            encoders = subprocess.check_output([binary, "-hide_banner", "-encoders"], text=True, errors="replace")
            return " ass " in filters and "libx264" in encoders
        except (OSError, subprocess.CalledProcessError):
            return False
    for binary in candidates:
        if usable(binary):return str(Path(shutil.which(binary) or binary).resolve())
    if not chosen:
        try:
            import imageio_ffmpeg
            binary = imageio_ffmpeg.get_ffmpeg_exe()
            if usable(binary):return str(Path(binary).resolve())
        except (ImportError, OSError, RuntimeError):
            pass
        try:
            import static_ffmpeg
            static_ffmpeg.add_paths()
            binary = shutil.which("ffmpeg")
            if usable(binary):return str(Path(binary).resolve())
        except (ImportError, OSError, RuntimeError):
            pass
    raise ValueError("缺少含 libass 和 libx264 的 FFmpeg。安装 imageio-ffmpeg 或 static-ffmpeg，或通过 --ffmpeg / ZH_DOC_FFMPEG 指定兼容的二进制")

def font():
    if os.getenv('ZH_DOC_FONT'):
        return os.environ['ZH_DOC_FONT']
    fallback={'darwin':'Hiragino Sans GB','win32':'Microsoft YaHei'}.get(sys.platform,'Noto Sans CJK SC')
    if shutil.which('fc-list'):
        result=subprocess.run(['fc-list',':lang=zh','-f','%{family}\n'],capture_output=True,text=True,errors='replace')
        names=[name.strip() for line in result.stdout.splitlines() for name in line.split(',') if name.strip()]
        for name in (fallback,'Noto Sans CJK SC','Source Han Sans SC','Microsoft YaHei','WenQuanYi Zen Hei'):
            if name in names:return name
        if names:return names[0]
    return fallback

def video_duration(info):
    """Use the video stream duration when available, otherwise the container duration."""
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    for value in (video.get("duration"), info.get("format", {}).get("duration")):
        try:
            duration = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(duration) and duration > 0:
            return duration
    raise ValueError("源片缺少可用的视频时长")


def inspect(stage=None):
    from edge_draft import interpreter
    print("Python",sys.version.split()[0],sys.executable)
    tools={name:shutil.which(name) for name in ("yt-dlp","aria2c","ffmpeg","ffprobe")}
    if not tools["yt-dlp"] and importlib.util.find_spec("yt_dlp"):
        tools["yt-dlp"]=sys.executable+" -m yt_dlp"
    for name,path in tools.items():
        print(name,path or "未找到")
    groups={
        "prepare":"numpy torch torchaudio demucs safetensors faster_whisper soundfile",
        "media":"numpy scipy soundfile soxr",
        "final":"requests",
        "optional_pitch":"parselmouth",
        "optional_encoder":"imageio_ffmpeg",
    }
    missing={}
    for name,modules in groups.items():
        absent=[m for m in modules.split() if importlib.util.find_spec(m) is None]
        missing[name]=absent
        print(name,"缺少 "+" ".join(absent) if absent else "模块可定位")
    models={kind:local_model(kind) for kind in MODELS}
    for kind,loc in models.items():
        print(kind,loc or "未找到完整默认缓存，可手动指定或运行 fetch_models.py --download")
    try:
        command=[interpreter(None),"-I","-B","-c",
                 "import edge_tts,inspect; assert 'boundary' in inspect.signature(edge_tts.Communicate).parameters"]
        edge=subprocess.run(command,capture_output=True,timeout=15)
        edge_ok=edge.returncode==0
    except (OSError,subprocess.TimeoutExpired):
        edge_ok=False
    print("Edge TTS","支持 WordBoundary" if edge_ok else "未找到兼容客户端，请检查环境和版本")
    try:
        encoder=render_ffmpeg()
        print("字幕压制",encoder)
    except ValueError as e:
        encoder=None
        print("字幕压制",str(e))
    print("候选字体",font(),"请用实际字幕确认字形")
    print("只检查本地可见性和部分工具能力，未加载模型或验证线上服务。")
    if not stage:return True
    require_tools=("yt-dlp","aria2c","ffmpeg","ffprobe") if stage=="download" else ("ffmpeg","ffprobe")
    errors=[x for x in require_tools if not tools[x]]
    if stage=="prepare":
        errors+=missing["prepare"]+[kind+" 模型" for kind,loc in models.items() if not loc]
    if stage in ("draft","final"):
        errors+=missing["media"]
        if not encoder:errors.append("字幕压制工具")
        if stage=="draft" and not edge_ok:errors.append("Edge TTS")
        if stage=="final":errors+=missing["final"]
    if errors:print("当前阶段缺项：",", ".join(errors))
    else:print("当前阶段本地条件初检通过")
    return not errors

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("download","prepare","draft","final"))
    a=parser.parse_args()
    raise SystemExit(0 if inspect(a.stage) else 1)
