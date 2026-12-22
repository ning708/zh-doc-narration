"""Losslessly concatenate multiple rendered chapter MP4s and merge global SRT,
chapter timestamps, and transcript files.
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

import runtime_tools


def probe_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    ).strip()
    return float(out)


def parse_srt_time(s):
    h, m, rest = s.split(":")
    sec, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000.0


def fmt_srt_time(t):
    ms = max(0, int(round(t * 1000)))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def fmt_mmss(t):
    s = int(round(t))
    return f"{s // 60:02d}:{s % 60:02d}"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output_dir", type=Path, help="合并输出目录")
    ap.add_argument("--part", action="append", required=True, help="分段 MP4 路径（按顺序重复传 --part）")
    ap.add_argument("--chapters-file", action="append", default=[], help="与 --part 一一对应的 chapters.json（可选）")
    ap.add_argument("--name", default="全片精剪版", help="输出文件名前缀")
    ap.add_argument("--ffmpeg", help="指定 FFmpeg 二进制路径")
    args = ap.parse_args()

    out_dir = args.output_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = runtime_tools.render_ffmpeg(args.ffmpeg) if args.ffmpeg else "ffmpeg"

    concat_list = out_dir / "_concat.txt"
    concat_lines = []
    global_srt = []
    global_chapters = []
    global_script = []
    offset = 0.0
    cap_idx = 1

    for idx, part_str in enumerate(args.part):
        mp4 = Path(part_str).expanduser().resolve(strict=True)
        dur = probe_duration(mp4)
        concat_lines.append(f"file '{mp4}'")
        print(f"Part {idx + 1}: {mp4.name} ({dur:.2f}s, offset={offset:.2f}s)")

        if idx < len(args.chapters_file):
            ch_path = Path(args.chapters_file[idx]).expanduser()
            if ch_path.is_file():
                for t, title in json.loads(ch_path.read_text(encoding="utf-8")):
                    global_chapters.append([round(offset + float(t), 2), title])

        srt = mp4.with_suffix(".srt")
        if srt.is_file():
            blocks = re.split(r"\n\n+", srt.read_text(encoding="utf-8").strip())
            for b in blocks:
                bl = b.splitlines()
                if len(bl) >= 3 and "-->" in bl[1]:
                    a_s, b_s = [x.strip() for x in bl[1].split("-->")]
                    global_srt.append(
                        f"{cap_idx}\n{fmt_srt_time(parse_srt_time(a_s) + offset)} --> {fmt_srt_time(parse_srt_time(b_s) + offset)}\n"
                        + "\n".join(bl[2:]) + "\n"
                    )
                    cap_idx += 1

        txt = mp4.with_name(mp4.stem + "_讲述稿.txt")
        if txt.is_file():
            for tl in txt.read_text(encoding="utf-8").splitlines():
                m = re.match(r"\[(\d+):(\d+):(\d+)\]\s*(.*)", tl)
                if m:
                    lt = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + offset
                    global_script.append(f"[{fmt_mmss(lt)}] {m[4]}")

        offset += dur

    concat_list.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    out_mp4 = out_dir / f"{args.name}.mp4"
    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-nostdin", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", "-movflags", "+faststart", str(out_mp4)],
        check=True,
    )
    concat_list.unlink(missing_ok=True)

    if global_srt:
        (out_dir / f"{args.name}.srt").write_text("\n".join(global_srt), encoding="utf-8")
    if global_chapters:
        (out_dir / f"{args.name}_章节表.txt").write_text(
            "\n".join(f"{fmt_mmss(t)} {title}" for t, title in global_chapters) + "\n", encoding="utf-8"
        )
    if global_script:
        (out_dir / f"{args.name}_讲述稿.txt").write_text("\n".join(global_script) + "\n", encoding="utf-8")

    subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", str(out_mp4), "-f", "null", "-"], check=True)
    final_dur = probe_duration(out_mp4)
    print(f"已合成全片：{out_mp4}（{final_dur:.2f}s = {fmt_mmss(final_dur)}，字幕 {cap_idx - 1} 条，章节 {len(global_chapters)} 个）")


if __name__ == "__main__":
    main()
