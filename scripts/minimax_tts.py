"""Optional MiniMax t2a_v2 (cloned voice) synthesizer & renderer for a work dir.

Features:
- Default dry-run cost estimate (no network calls without --send --approved).
- Reads MINIMAX_API_KEY from environment or --env file (never prints/stores keys).
- SHA256 local cache under <work>/minimax/_cache/ (reuses unchanged requests).
- Smart initial speed estimation to reduce out-of-window retries.
- Automatic RPM rate-limit (status_code=1002) backoff retry (unbilled).
- Reuses narration_audio.py EQ/compressor, applies ducked ambience bed, loudnorm,
  above.json subtitle avoidance, and renders hard-subtitled MP4 + SRT + report.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import runtime_tools
from narration_audio import process, read_profile

ENDPOINT = "https://api.minimaxi.com/v1/t2a_v2"
SR_MIX = 48000
PRICE_PER_10K = {
    "speech-2.6-hd": 3.50,
    "speech-2.8-hd": 3.50,
    "speech-02-hd": 3.50,
    "speech-2.6-turbo": 2.00,
    "speech-2.8-turbo": 2.00,
    "speech-02-turbo": 2.00,
}


def load_api_key(env_file=None):
    key = os.getenv("MINIMAX_API_KEY", "").strip()
    if key:
        return key
    candidates = [Path(env_file).expanduser()] if env_file else [Path.home() / ".config" / "minimax.env"]
    for path in candidates:
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("MINIMAX_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("未找到 MINIMAX_API_KEY，请通过环境变量或 --env 文件提供")


def billed_chars(text):
    total = 0
    for ch in text:
        if "\u4e00" <= ch <= "\u9fff":
            total += 2
        elif not ch.isspace():
            total += 1
    return total


def smart_initial_speed(text, max_slot, sec_per_billed=0.108, overhead=0.35):
    est_1x = billed_chars(text) * sec_per_billed + overhead
    if est_1x <= max_slot * 0.94:
        return 1.00
    return round(min(1.18, max(1.04, est_1x / (max_slot * 0.94))), 2)


def cache_sig(model, voice_id, speed, text):
    return hashlib.sha256(f"{model}|{voice_id}|{speed:.2f}|{text}".encode("utf-8")).hexdigest()[:24]


def find_cached(sig, cache_dirs):
    for d in cache_dirs:
        mp3 = d / f"{sig}.mp3"
        meta = d / f"{sig}.json"
        if mp3.is_file() and meta.is_file():
            return mp3, json.loads(meta.read_text(encoding="utf-8"))
    return None, None


def call_minimax(key, model, voice_id, text, speed, primary_cache, extra_caches):
    import requests

    sig = cache_sig(model, voice_id, speed, text)
    mp3_hit, meta_hit = find_cached(sig, [primary_cache, *extra_caches])
    if mp3_hit is not None:
        return mp3_hit, meta_hit, True

    mp3_path = primary_cache / f"{sig}.mp3"
    meta_path = primary_cache / f"{sig}.json"
    payload = {
        "model": model,
        "text": text,
        "stream": False,
        "voice_setting": {"voice_id": voice_id, "speed": round(speed, 2), "vol": 1.0, "pitch": 0},
        "audio_setting": {"sample_rate": 32000, "bitrate": 128000, "format": "mp3", "channel": 1},
    }
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    for attempt in range(5):
        resp = requests.post(ENDPOINT, headers=headers, json=payload, timeout=(12, 90))
        data = resp.json()
        base = data.get("base_resp", {})
        code = base.get("status_code")
        if code == 1002:
            print(f"  [RPM 限流] 等待 12s 后重试 ({attempt + 1}/5)...", flush=True)
            time.sleep(12)
            continue
        if resp.status_code != 200 or code != 0:
            raise RuntimeError(f"MiniMax 错误 HTTP {resp.status_code} code={code} msg={base.get('status_msg')}")
        audio_hex = (data.get("data") or {}).get("audio")
        if not audio_hex:
            raise RuntimeError("MiniMax 返回空音频")
        mp3_path.write_bytes(bytes.fromhex(audio_hex))
        meta = {
            "model": model,
            "voice_id": voice_id,
            "speed": round(speed, 2),
            "text": text,
            "usage_characters": (data.get("extra_info") or {}).get("usage_characters"),
            "estimated_billed_chars": billed_chars(text),
            "trace_id": data.get("trace_id"),
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return mp3_path, meta, False
    raise RuntimeError("RPM 限流重试次数耗尽")


def format_srt_time(t):
    ms = max(0, int(round(t * 1000)))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_ass_time(t):
    cs = max(0, int(round(t * 100)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def load_rows(work):
    rows = []
    for raw in (work / "译稿.txt").read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        a, b, role, text = raw.split(maxsplit=3)
        if role != "主":
            raise ValueError(f"当前仅支持角色主：{raw}")
        rows.append((float(a), float(b), text))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path, help="工作目录（含 source.json、译稿.txt、音乐环境.wav）")
    ap.add_argument("--voice-id", required=True, help="已激活的 MiniMax 音色 ID")
    ap.add_argument("--model", default="speech-2.6-hd", help="MiniMax 语音模型（默认 speech-2.6-hd）")
    ap.add_argument("--env", type=Path, help="含 MINIMAX_API_KEY 的受保护 .env 文件路径")
    ap.add_argument("--cache-dir", type=Path, action="append", default=[], help="额外复用的缓存目录")
    ap.add_argument("--bg-base-db", type=float, default=-0.5, help="无旁白段背景增益 dB（默认 -0.5）")
    ap.add_argument("--bg-duck-db", type=float, default=-9.5, help="有旁白闪避段背景增益 dB（默认 -9.5）")
    ap.add_argument("--ffmpeg", help="指定含 libass 和 libx264 的 FFmpeg")
    ap.add_argument("--font", default=runtime_tools.font(), help="硬字幕字体名称")
    ap.add_argument("--output-name", default="中文MiniMax版", help="输出文件名前缀")
    ap.add_argument("--max-chars", type=int, help="可选计费字符上限保护")
    ap.add_argument("--approved", action="store_true", help="已获得本次付费授权")
    ap.add_argument("--send", action="store_true", help="实际发起在线合成并渲染")
    args = ap.parse_args()

    work = args.work.resolve()
    rows = load_rows(work)
    price = PRICE_PER_10K.get(args.model, 3.50)
    total_han = sum(sum(1 for c in t.replace("|", "") if "\u4e00" <= c <= "\u9fff") for _, _, t in rows)
    total_bc = sum(billed_chars(t.replace("|", "")) for _, _, t in rows)
    tight = [a for a, b, t in rows if sum(1 for c in t.replace("|", "") if "\u4e00" <= c <= "\u9fff") / (b - a) > 4.6]
    long_sub = [a for a, _, t in rows if any(len(c) > 19 for c in t.split("|"))]

    print(f"模型={args.model} 音色={args.voice_id} 句数={len(rows)} 汉字={total_han} 计费字符={total_bc}")
    print(f"预估费用（{price:.2f} 元/万字符）：理想 ¥{total_bc/10000*price:.4f} / 含约12%重跑余量 ¥{total_bc*1.12/10000*price:.4f}")
    if tight:
        print("语速偏紧(>4.6字/秒):", tight)
    if long_sub:
        print("超长字幕(>19字):", long_sub)

    if not args.send:
        print("以上为离线预估，未调用 API。确认授权后加 --approved --send 执行。")
        return
    if not args.approved:
        ap.error("在线合成需显式确认授权并传 --approved")
    if args.max_chars and total_bc > args.max_chars:
        ap.error(f"预计计费字符 {total_bc} 超过上限 --max-chars {args.max_chars}")

    import numpy as np
    import soundfile as sf
    import soxr

    key = load_api_key(args.env)
    encoder = runtime_tools.render_ffmpeg(args.ffmpeg)
    meta = json.loads((work / "source.json").read_text(encoding="utf-8"))
    total_sec = float(meta["seconds"])
    edits = meta.get("edit")
    src_video = meta["source"]
    above_ranges = json.loads((work / "above.json").read_text(encoding="utf-8")) if (work / "above.json").is_file() else []

    primary_cache = work / "minimax" / "_cache"
    seg_dir = work / "minimax" / "segments"
    out_dir = work / "minimax" / "交付"
    for d in (primary_cache, seg_dir, out_dir):
        d.mkdir(parents=True, exist_ok=True)
    extra_caches = [p.expanduser().resolve() for p in args.cache_dir]

    total_api_chars = 0
    total_requests = 0
    placed = []
    report = []

    for idx, (a, b, raw_text) in enumerate(rows, 1):
        plain = raw_text.replace("|", "")
        next_start = rows[idx][0] if idx < len(rows) else total_sec - 0.4
        max_slot = max(1.0, next_start - a - 0.25)
        speed = smart_initial_speed(plain, max_slot)

        for retry in range(3):
            mp3_path, m, cached = call_minimax(key, args.model, args.voice_id, plain, speed, primary_cache, extra_caches)
            tmp = work / "minimax" / "_dec.tmp.wav"
            subprocess.run(
                [encoder, "-v", "error", "-y", "-nostdin", "-i", str(mp3_path), "-ac", "1", "-ar", str(SR_MIX), "-c:a", "pcm_s16le", str(tmp)],
                check=True,
            )
            audio, _ = sf.read(str(tmp), dtype="float32")
            tmp.unlink(missing_ok=True)
            dur = len(audio) / SR_MIX
            if not cached:
                total_requests += 1
                total_api_chars += int(m.get("usage_characters") or 0)
            tag = "CACHE" if cached else f"API(u={m.get('usage_characters')})"
            print(f"[{idx:02d}/{len(rows)}] {a:6.2f}s speed={speed:.2f} dur={dur:.2f}s (slot={max_slot:.2f}s) {tag}", flush=True)
            if dur <= max_slot or retry == 2 or speed >= 1.25:
                break
            needed = min(1.25, max(speed + 0.06, speed * (dur / max_slot) * 1.03))
            if needed <= speed + 0.01:
                break
            speed = round(needed, 2)
            time.sleep(0.5)

        (seg_dir / f"seg_{idx:02d}.mp3").write_bytes(mp3_path.read_bytes())
        placed.append((a, b, dur, raw_text, audio))
        report.append({
            "index": idx, "start": a, "target_end": b, "actual_end": round(a + dur, 3),
            "duration": round(dur, 3), "slot": round(max_slot, 3), "speed": speed,
            "text": plain, "usage_characters": m.get("usage_characters"), "cached": cached,
        })
        if not cached:
            time.sleep(0.45)

    n_samples = int(round(total_sec * SR_MIX))
    narr_raw = np.zeros(n_samples, dtype=np.float32)
    for a, b, dur, raw_text, audio in placed:
        st = int(round(a * SR_MIX))
        end = min(n_samples, st + len(audio))
        if end > st:
            narr_raw[st:end] += audio[: end - st]
    narr_track = np.clip(process(narr_raw, read_profile(work / "mix.json" if (work / "mix.json").is_file() else None)), -0.98, 0.98)

    bg_src, bg_sr = sf.read(str(work / "音乐环境.wav"), dtype="float32")
    bg_48 = soxr.resample(bg_src, bg_sr, SR_MIX) if bg_sr != SR_MIX else bg_src
    bg_48 = np.pad(bg_48, ((0, n_samples - len(bg_48)), (0, 0))) if len(bg_48) < n_samples else bg_48[:n_samples]

    env = np.zeros(n_samples, dtype=np.float32)
    pad = int(0.18 * SR_MIX)
    for a, b, dur, _, _ in placed:
        env[max(0, int(round(a * SR_MIX)) - pad):min(n_samples, int(round((a + dur) * SR_MIX)) + pad)] = 1.0
    win = int(0.25 * SR_MIX)
    smooth = np.convolve(env, np.ones(win, dtype=np.float32) / win, mode="same")
    bg_gain = (10 ** (args.bg_base_db / 20.0)) * (1.0 - smooth) + (10 ** (args.bg_duck_db / 20.0)) * smooth
    mixed = bg_48 * bg_gain[:, None] + narr_track[:, None]

    fade = int(1.0 * SR_MIX)
    mixed[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)[:, None]

    sf.write(str(out_dir / f"{args.output_name}_人声.wav"), narr_track, SR_MIX, subtype="PCM_16")
    mix_raw = work / "minimax" / "mix_raw.wav"
    mix_norm = out_dir / f"{args.output_name}_混音.wav"
    sf.write(str(mix_raw), np.clip(mixed, -0.99, 0.99), SR_MIX, subtype="PCM_24")
    subprocess.run(
        [encoder, "-v", "error", "-y", "-nostdin", "-i", str(mix_raw),
         "-af", "loudnorm=I=-17:TP=-1.5:LRA=11", "-ar", str(SR_MIX), "-ac", "2", "-c:a", "pcm_s16le", str(mix_norm)],
        check=True,
    )

    srt_lines, ass_events, transcript_lines = [], [], []
    cap_idx = 1
    for a, b, dur, raw_text, _ in placed:
        transcript_lines.append(f"[{format_srt_time(a)[:8]}] {raw_text.replace('|', '')}")
        chunks = [c.strip() for c in raw_text.split("|") if c.strip()]
        weights = [max(1, len(re.sub(r"\W", "", c))) for c in chunks]
        total_w = sum(weights)
        cur = a
        for i, (chunk, w) in enumerate(zip(chunks, weights)):
            end = a + dur if i == len(chunks) - 1 else cur + dur * (w / total_w)
            clean = chunk.rstrip("，。；、！？—") if len(chunks) > 1 and i < len(chunks) - 1 else chunk.rstrip("。")
            mid = (cur + end) / 2.0
            style = "Above" if any(x <= mid <= y for x, y in above_ranges) else "Default"
            srt_lines.append(f"{cap_idx}\n{format_srt_time(cur)} --> {format_srt_time(end)}\n{clean}\n")
            ass_events.append(f"Dialogue: 0,{format_ass_time(cur)},{format_ass_time(end)},{style},,0,0,0,,{clean}")
            cap_idx += 1
            cur = end

    srt_path = out_dir / f"{args.output_name}.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    (out_dir / f"{args.output_name}_讲述稿.txt").write_text("\n".join(transcript_lines) + "\n", encoding="utf-8")

    ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{args.font},36,&H00FFFFFF,&H000000FF,&H00111111,&H80000000,-1,0,0,0,100,100,0,0,1,2.6,1.0,2,40,40,42,1
Style: Above,{args.font},36,&H00FFFFFF,&H000000FF,&H00111111,&H80000000,-1,0,0,0,100,100,0,0,1,2.6,1.0,2,40,40,145,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ass_path = work / "minimax" / "subs.ass"
    ass_path.write_text(ass_header + "\n".join(ass_events) + "\n", encoding="utf-8")

    escaped_ass = str(ass_path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    mp4_path = out_dir / f"{args.output_name}.mp4"
    if edits:
        fc_parts, v_labels = [], []
        for i, (src_a, src_b, _) in enumerate(edits):
            fc_parts.append(f"[0:v]trim=start={src_a}:end={src_b},setpts=PTS-STARTPTS[v{i}]")
            v_labels.append(f"[v{i}]")
        fc_parts.append(f"{''.join(v_labels)}concat=n={len(edits)}:v=1:a=0,scale=1280:720,fps=30,ass='{escaped_ass}'[vout]")
        cmd = [
            encoder, "-v", "error", "-y", "-nostdin",
            "-i", str(src_video), "-i", str(mix_norm),
            "-filter_complex", ";".join(fc_parts),
            "-map", "[vout]", "-map", "1:a:0",
        ]
    else:
        start_sec = float(meta.get("start", 0.0))
        cmd = [
            encoder, "-v", "error", "-y", "-nostdin",
            "-ss", str(start_sec), "-t", str(total_sec),
            "-i", str(src_video), "-i", str(mix_norm),
            "-vf", f"scale=1280:720,fps=30,ass='{escaped_ass}'",
            "-map", "0:v:0", "-map", "1:a:0",
        ]
    cmd += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR_MIX), "-ac", "2",
        "-movflags", "+faststart", str(mp4_path),
    ]
    subprocess.run(cmd, check=True)

    actual_cost = total_api_chars / 10000.0 * price
    (work / "minimax" / "minimax_report.json").write_text(
        json.dumps({
            "model": args.model, "voice_id": args.voice_id, "seconds": total_sec,
            "bg_base_db": args.bg_base_db, "bg_duck_db": args.bg_duck_db,
            "lines": len(rows), "captions": cap_idx - 1,
            "new_api_requests": total_requests, "usage_characters": total_api_chars,
            "estimated_cost_rmb": round(actual_cost, 4), "output_mp4": str(mp4_path), "segments": report,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"完成：{mp4_path} | 新增请求={total_requests} | usage_characters={total_api_chars} | 预估费用=¥{actual_cost:.4f}")


if __name__ == "__main__":
    main()
