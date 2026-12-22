"""Create equal-loudness local voice auditions from user-supplied audio, without TTS calls."""
import argparse
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np
from scipy.signal import welch
import soundfile as sf

from narration_audio import SAMPLE_RATE, db, process, read_profile


def read_audio(path):
    data = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0",
        "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"
    ])
    samples = np.frombuffer(data, dtype="<f4").astype(np.float64)
    if len(samples) < SAMPLE_RATE // 2 or not np.isfinite(samples).all() or np.max(np.abs(samples)) < 1e-7:
        raise ValueError(f"需要至少半秒有效人声 {path}")
    return samples


def measure(path):
    result = subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path),
        "-af", "ebur128=peak=true", "-f", "null", "-"
    ], capture_output=True, text=True, check=True)
    summary = result.stderr.split("Summary:")[-1]

    def metric(label):
        match = re.search(rf"{label}:\s*(-?\d+(?:\.\d+)?)", summary)
        if not match:
            raise ValueError(f"无法测量 {label} {path}")
        return float(match[1])

    loudness, peak = metric("I"), metric("Peak")
    if loudness < -65:
        raise ValueError(f"样本过轻或缺少可测语音 {path}")
    return loudness, peak


def acoustic_stats(x, praat, floor, ceiling):
    freq, power = welch(x, SAMPLE_RATE, nperseg=4800, noverlap=3840, nfft=9600)
    total = power[(freq >= 60) & (freq < 10000)].sum()
    bands = {}
    for a, b in [(60, 140), (140, 330), (330, 1200), (1200, 3800), (3800, 10000)]:
        value = power[(freq >= a) & (freq < b)].sum()
        bands[f"{a}-{b}_Hz"] = round(10*math.log10(max(value/max(total, 1e-30), 1e-12)), 2)
    pitch = None
    if praat is not None:
        sound = praat.Sound(x, sampling_frequency=SAMPLE_RATE)
        track = sound.to_pitch_ac(time_step=.01, pitch_floor=floor, pitch_ceiling=ceiling)
        voiced = track.selected_array["frequency"]
        voiced = voiced[voiced > 0]
        if len(voiced):
            pitch = {k: round(float(v), 1) for k, v in
                     zip(("p10", "median", "p90"), np.percentile(voiced, [10, 50, 90]))}
    return {"duration_sec": round(len(x)/SAMPLE_RATE, 4), "f0_hz": pitch, "relative_band_db": bands}


def alter_resonance(x, praat, args):
    from parselmouth.praat import call
    sound = praat.Sound(x, sampling_frequency=SAMPLE_RATE)
    pitch = sound.to_pitch_ac(time_step=.01, pitch_floor=args.f0_floor, pitch_ceiling=args.f0_ceiling)
    voiced = pitch.selected_array["frequency"]
    voiced = voiced[voiced > 0]
    if not len(voiced):
        raise ValueError("没有可估计的基频，请检查人声或调整基频搜索区间")
    target = float(np.median(voiced))*2**(args.pitch_semitones/12)
    modified = call([sound, pitch], "Change gender", args.formant_ratio,
                    target, args.pitch_range, 1.0).values[0]
    # Preserve sample count. A larger change needs fresh subtitle timing and manual review.
    if abs(len(modified)-len(x)) > round(.03*SAMPLE_RATE):
        raise ValueError("实验变调改变了时长，请单独校时")
    out = np.zeros(len(x))
    n = min(len(x), len(modified))
    out[:n] = modified[:n]
    return out


def named_paths(items, parser):
    pairs = []
    seen = set()
    for item in items:
        name, sep, raw = item.partition("=")
        if not sep or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name) or name in seen:
            parser.error("请使用唯一的 ASCII 名称=路径，例如 take1=/path/voice.wav")
        seen.add(name)
        pairs.append((name, Path(raw).expanduser().resolve(strict=True)))
    return pairs


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path, help="新的试听目录")
    p.add_argument("--candidate", action="append", required=True, help="名称=音频路径，可重复")
    p.add_argument("--reference", type=Path, help="可选的参考干音，仅做等响度匹配")
    p.add_argument("--profile", action="append", default=[], help="名称=自定义 mix.json，可重复")
    p.add_argument("--target-lufs", type=float, default=-22)
    p.add_argument("--peak-ceiling", type=float, default=-1)
    p.add_argument("--pitch-semitones", type=float, default=0)
    p.add_argument("--formant-ratio", type=float, default=1)
    p.add_argument("--pitch-range", type=float, default=1)
    p.add_argument("--f0-floor", type=float, default=60)
    p.add_argument("--f0-ceiling", type=float, default=400)
    args = p.parse_args()
    if not (-35<=args.target_lufs<=-16 and -6<=args.peak_ceiling<=-1 and
            -4<=args.pitch_semitones<=4 and .90<=args.formant_ratio<=1.10 and
            .7<=args.pitch_range<=1.3 and 40<=args.f0_floor<args.f0_ceiling<=800):
        p.error("检查响度、音高或共振峰参数")
    if args.output.exists():
        p.error("试听目录已存在，请指定新目录")
    candidates = named_paths(args.candidate, p)
    profiles = [("production", read_profile())]
    for name, path in named_paths(args.profile, p):
        if name in ("raw", "production", "resonance"):
            p.error("自定义 profile 需使用其他名称")
        profiles.append((name, read_profile(path)))
    resonance = (args.pitch_semitones, args.formant_ratio, args.pitch_range) != (0, 1, 1)
    try:
        import parselmouth as praat
    except ImportError:
        praat = None
        if resonance:
            p.error("实验基频和共振峰处理需要 praat-parselmouth")
    entries = []
    if args.reference:
        entries.append(("reference", read_audio(args.reference), {"kind": "reference"}))
    for name, path in candidates:
        x = read_audio(path)
        entries.append((f"{name}-raw", x, {"kind": "raw", "candidate": name}))
        for profile_name, profile in profiles:
            entries.append((f"{name}-{profile_name}", process(x, profile),
                            {"kind": profile_name, "candidate": name, "mix": profile}))
        if resonance:
            x_adj = alter_resonance(x, praat, args)
            entries.append((f"{name}-resonance", process(x_adj, profiles[0][1]), {
                "kind": "resonance", "candidate": name, "mix": profiles[0][1],
                "pitch_semitones": args.pitch_semitones, "formant_ratio": args.formant_ratio,
                "pitch_range": args.pitch_range
            }))
    if len({name for name, _, _ in entries}) != len(entries):
        p.error("候选和配置名称组合重复，请换一个名称")
    with tempfile.TemporaryDirectory(prefix="voice-audition-") as tmp:
        temp = Path(tmp)/"sample.wav"
        assessed = []
        for name, x, options in entries:
            sf.write(temp, x, SAMPLE_RATE, subtype="FLOAT")
            loudness, peak = measure(temp)
            assessed.append((name, x, options, loudness, peak))
        # A common lower target avoids clipping a louder transient without modifying dynamics.
        target = min([args.target_lufs] + [lu + args.peak_ceiling - pk - .2
                                          for _, _, _, lu, pk in assessed])
        args.output.mkdir(parents=True)
        records = []
        for name, x, options, loudness, peak in assessed:
            out = args.output/(name+".wav")
            y = x*db(target-loudness)
            if not np.isfinite(y).all() or np.max(np.abs(y))>=1:
                raise ValueError(f"归一化后可能削波 {name}")
            sf.write(out, y, SAMPLE_RATE, subtype="PCM_24")
            actual_lu, actual_pk = measure(out)
            if actual_pk>args.peak_ceiling+.1 or abs(actual_lu-target)>.4:
                raise ValueError(f"等响度或峰值检查失败 {name}")
            data = {"file": out.name, **options, "input_lufs": loudness,
                    "output_lufs": actual_lu, "true_peak_dbtp": actual_pk,
                    **acoustic_stats(y, praat, args.f0_floor, args.f0_ceiling)}
            records.append(data)
            print(out.name, actual_lu, "LUFS", actual_pk, "dBTP")
        summary = {"target_lufs": round(target, 2), "requested_lufs": args.target_lufs,
                   "true_peak_ceiling_dbtp": args.peak_ceiling, "sample_rate": SAMPLE_RATE,
                   "f0_search_hz": [args.f0_floor, args.f0_ceiling],
                   "f0_available": praat is not None, "samples": records}
        (args.output/"试听测量.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                                encoding="utf-8")


if __name__ == "__main__":
    main()
