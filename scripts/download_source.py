"""Download one selected video with parallel transfers and verify the resulting local source."""
import argparse
import json
import math
import importlib.util
import sys
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

import runtime_tools


def download_command(args, output, result_file, cookies=None):
    yt = [sys.executable, "-m", "yt_dlp"] if importlib.util.find_spec("yt_dlp") else [shutil.which("yt-dlp")]
    ffmpeg = shutil.which("ffmpeg")
    if not yt[0] or not ffmpeg or not shutil.which("ffprobe"):
        raise ValueError("需要 yt-dlp、ffmpeg 和 ffprobe，请先检查运行环境")
    if not args.native and not shutil.which("aria2c"):
        raise ValueError("未找到 aria2c，请安装后使用高速下载，或明确选择 --native")
    fmt = args.format or (
        f"bv*[height<={args.height}]+ba/b[height<={args.height}]/bv*+ba/b"
    )
    command = [
        *yt, "--ignore-config", "--no-playlist", "--playlist-items", "1",
        "--match-filters", "!is_live & !is_upcoming & !playlist_index",
        "--no-overwrites", "--continue", "--part", "--no-mtime",
        "--retries", "5", "--fragment-retries", "5", "--extractor-retries", "3",
        "--abort-on-unavailable-fragments", "--socket-timeout", "25",
        "--concurrent-fragments", str(args.fragments),
        "--format", fmt, "--format-sort", f"res:{args.height},vcodec:h264,acodec:aac",
        "--merge-output-format", "mp4/mkv", "--ffmpeg-location", ffmpeg,
        "--paths", str(output), "--output", "%(extractor_key)s-%(id)s-%(format_id)s.%(ext)s",
        "--no-write-subs", "--no-write-auto-subs", "--no-simulate", "--newline", "--progress",
        "--progress-delta", "1",
        "--print-to-file", "after_move:%(.{id,extractor_key,title,duration,filepath,format_id})j",
        str(result_file),
    ]
    if args.native:
        command.extend(["--downloader", "native"])
    else:
        command.extend([
            "--downloader", "aria2c", "--downloader", "dash,m3u8:native",
            "--downloader-args",
            f"aria2c:-x{args.connections} -s{args.connections} -k1M --file-allocation=none "
            "--max-tries=4 --retry-wait=2 --summary-interval=2",
        ])
    if cookies:
        command.extend(["--cookies", str(cookies)])
    command.extend(["--", args.url])
    return command


def verify(path, expected, full):
    if not path.is_file() or path.stat().st_size <= 0:
        raise ValueError("未找到完整的输出视频")
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)
    ]))
    videos = [s for s in info["streams"] if s["codec_type"] == "video"
              and not s.get("disposition", {}).get("attached_pic")]
    audios = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if not videos or not audios:
        raise ValueError("下载文件缺少独立视频或音频轨")
    video = videos[0]
    duration = runtime_tools.video_duration(info)
    try:
        expected = float(expected)
    except (TypeError, ValueError):
        expected = None
    if expected and math.isfinite(expected) and abs(duration-expected) > max(2, min(5, expected*.003)):
        raise ValueError(f"下载时长 {duration:.2f} 秒与来源 {expected:.2f} 秒不符")
    base = ["ffmpeg", "-nostdin", "-v", "error", "-xerror"]
    if full:
        subprocess.run(base+["-i", str(path), "-map", "0:v:0", "-map", "0:a:0",
                             "-f", "null", "-"], check=True)
    else:
        for start in sorted({0, max(0, duration-2)}):
            subprocess.run(base+["-ss", str(start), "-i", str(path), "-t", "2",
                                 "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
                           check=True)
    return {
        "seconds": duration, "width": video["width"], "height": video["height"],
        "fps": video.get("avg_frame_rate"), "video_codec": video["codec_name"],
        "audio_codec": audios[0]["codec_name"], "audio_tracks": len(audios),
        "bytes": path.stat().st_size, "mtime_ns": path.stat().st_mtime_ns,
        "verification": "full_decode" if full else "probe_and_endpoints",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="已选定的单个视频链接")
    parser.add_argument("output", type=Path, help="独立的原片目录")
    parser.add_argument("--height", type=int, default=1080, help="优先分辨率上限，默认 1080p")
    parser.add_argument("--connections", type=int, default=16, help="aria2c 单文件并发连接数")
    parser.add_argument("--fragments", type=int, default=16, help="原生 DASH/HLS 并发分片数")
    parser.add_argument("--format", help="用户确有规格要求时覆盖 yt-dlp 格式表达式")
    parser.add_argument("--native", action="store_true", help="显式改用 yt-dlp 原生下载器恢复")
    parser.add_argument("--cookies", type=Path, help="仅使用本次获准使用的 Netscape cookies 文件")
    parser.add_argument("--verify-full", action="store_true", help="额外做全片解码检查")
    args = parser.parse_args()
    try:
        parsed = urlsplit(args.url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            parser.error("请提供 HTTP(S) 视频链接")
    except ValueError:
        parser.error("链接格式错误")
    if not (144 <= args.height <= 8640 and 1 <= args.connections <= 16 and 1 <= args.fragments <= 32):
        parser.error("检查分辨率和并发数")
    output = args.output.expanduser().resolve()
    # Use a per-invocation result file, so a previous success never stands in for a new download.
    with tempfile.TemporaryDirectory(prefix="zh-video-download-") as td:
        temp = Path(td)
        result_file = temp/"download.jsonl"
        cookies = None
        if args.cookies:
            cookies = temp/"cookies.txt"
            shutil.copyfile(args.cookies.expanduser().resolve(strict=True), cookies)
        command = download_command(args, output, result_file, cookies)
        output.mkdir(parents=True, exist_ok=True)
        print("下载开始：", "yt-dlp 原生" if args.native else "yt-dlp + aria2c",
              f"目标 {args.height}p，分片并发 {args.fragments}", flush=True)
        subprocess.run(command, check=True)
        rows = [json.loads(line) for line in result_file.read_text(encoding="utf-8").splitlines()
                if line.strip()] if result_file.exists() else []
        if len(rows) != 1:
            raise ValueError("需要且仅应获得一条完整视频，请检查是否为具体视频链接、是否已完成下载")
        item = rows[0]
        path = Path(item["filepath"]).resolve(strict=True)
        if not path.is_relative_to(output):
            raise ValueError("输出路径超出指定原片目录")
        report = verify(path, item.get("duration"), args.verify_full)
        # Avoid recording signed source URLs or cookies. The video ID identifies the selected work.
        record = {
            "path": str(path), "id": item.get("id"), "extractor": item.get("extractor_key"),
            "title": item.get("title"), "format_id": item.get("format_id"),
            "requested_height": args.height, "download_mode": "native" if args.native else "aria2c",
            **report,
        }
        metadata = path.with_suffix(path.suffix+".download.json")
        staged = metadata.with_suffix(metadata.suffix+".tmp")
        staged.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        staged.replace(metadata)
        print(f"已取得原片 {report['width']}×{report['height']}，{report['seconds']:.2f} 秒")
        print("SOURCE_PATH="+str(path))
        print("DOWNLOAD_RECORD="+str(metadata))


if __name__ == "__main__":
    main()
