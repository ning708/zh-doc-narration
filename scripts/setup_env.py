"""Plan or prepare an isolated narration environment. Installing/fetching is explicit."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import venv


def commands(python, stage, torch_version, pitch_tools=False):
    base = [str(python), "-m", "pip", "install"]
    if stage == "download":
        return [base+["yt-dlp[default]"]]
    media = ["numpy", "scipy", "soundfile", "soxr", "imageio-ffmpeg",
             "requests", "edge-tts", "huggingface-hub"]
    result = []
    if stage in ("prepare", "full"):
        # Keep torch and torchaudio on the same release. The pipeline uses CPU inference.
        pair = base+[f"torch=={torch_version}", f"torchaudio=={torch_version}"]
        if sys.platform in ("linux", "win32"):
            pair += ["--index-url", "https://download.pytorch.org/whl/cpu"]
        result.append(pair)
        media += ["demucs==4.0.1", "safetensors", "faster-whisper==1.2.1", "av>=11,<18"]
    if stage == "full":
        media += ["yt-dlp[default]"]
    if pitch_tools:media += ["praat-parselmouth"]
    result.append(base+media)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("environment", type=Path, help="项目或自定义环境目录")
    p.add_argument("--stage", choices=("download", "media", "prepare", "full"), default="full")
    p.add_argument("--torch-version", default="2.10.0")
    p.add_argument("--apply", action="store_true", help="创建环境并安装 Python 依赖，可联网")
    p.add_argument("--models", action="store_true", help="随分轨环境准备两份模型，需 --apply")
    p.add_argument("--pitch-tools", action="store_true", help="附加可选的 Praat 基频/共振峰工具")
    args = p.parse_args()
    target = args.environment.expanduser().resolve()
    if target.exists() and any(target.iterdir()) and not (target/"pyvenv.cfg").is_file():
        p.error("选用专门的虚拟环境目录，不在普通项目目录内安装")
    if args.models and args.stage not in ("prepare", "full"):
        p.error("--models 适用于 prepare 或 full")
    python = target/("Scripts/python.exe" if os.name == "nt" else "bin/python")
    steps = commands(python, args.stage, args.torch_version, args.pitch_tools)
    print("环境 Python", python, flush=True)
    print("准备阶段", args.stage)
    for step in steps:
        print(shlex.join(step) if os.name != "nt" else subprocess.list2cmdline(step))
    if args.models:
        print("模型准备：HTDemucs 与 faster-whisper-medium（首次约 1.6 GB）")
    if not args.apply:
        print("以上为执行计划，使用 --apply 才实际安装")
        return
    if not python.is_file():
        venv.EnvBuilder(with_pip=True).create(target)
    for step in steps:
        subprocess.run(step, check=True)
    scripts = Path(__file__).resolve().parent
    if args.models:
        subprocess.run([str(python), "-B", str(scripts/"fetch_models.py"), "--download"], check=True)
    print("PYTHON_PATH="+str(python))
    subprocess.run([str(python), "-B", str(scripts/"runtime_tools.py")], check=True)


if __name__ == "__main__":
    main()
