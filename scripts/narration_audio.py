"""Shared narration processing for the production renderer and local voice auditions."""
import json
import math
from pathlib import Path

import numpy as np
from scipy import signal as sg, ndimage as ndi

SAMPLE_RATE = 48000
DEFAULT_PROFILE = {
    "highpass_hz": 57.0,
    "eq": [[142, 0.85, 0.88], [330, -1.1, 0.9], [3150, 1.1, 0.92]],
    "compression_max_db": 5.0,
    "voice_level_db": -19.45,
}


def read_profile(path: Path | None = None):
    """A partial JSON object overrides the standard settings."""
    supplied = json.loads(path.read_text(encoding="utf-8")) if path is not None else {}
    if not isinstance(supplied, dict) or supplied.keys() - DEFAULT_PROFILE.keys():
        raise ValueError("mix.json 包含未知参数")
    profile = {**DEFAULT_PROFILE, **supplied}

    def in_range(value, low, high):
        return type(value) in (int, float) and math.isfinite(value) and low <= value <= high

    for key, low, high in (
        ("highpass_hz", 20, 180),
        ("compression_max_db", 0, 12),
        ("voice_level_db", -28, -14),
    ):
        if not in_range(profile[key], low, high):
            raise ValueError(f"检查 {key}，范围 {low} 至 {high}")
    eq = profile["eq"]
    if not isinstance(eq, list) or len(eq) > 12:
        raise ValueError("eq 需要包含最多 12 组中心频率、增益和 Q 的数组")
    for band in eq:
        if (
            not isinstance(band, list)
            or len(band) != 3
            or not in_range(band[0], 30, 18000)
            or not in_range(band[1], -12, 12)
            or not in_range(band[2], 0.25, 8)
        ):
            raise ValueError(f"无效 EQ 参数 {band!r}")
    return profile


def db(gain):
    return 10 ** (gain / 20)


def klevel(x):
    """Original per-cue K-weighted level approximation at 48 kHz."""
    v = sg.lfilter([1.53512486, -2.69169619, 1.19839281], [1, -1.69065929, .73248077], x)
    v = sg.lfilter([1, -2, 1], [1, -1.99004745, .99007225], v)
    block = SAMPLE_RATE // 10
    w = np.pad(v**2, (0, (-len(v)) % block)).reshape(-1, block).mean(1)
    w = np.convolve(w, [.25]*4, 'valid')
    active = w[w > .1*w.mean()]
    if not len(active) or not np.isfinite(active).all():
        raise ValueError("旁白没有可用的有效信号")
    return -.691 + 10*np.log10(1e-12 + active.mean())


def peaking_eq(x, frequency, gain, q):
    amplitude = 10 ** (gain / 40)
    w = 2*np.pi*frequency/SAMPLE_RATE
    alpha = np.sin(w)/(2*q)
    c = -2*np.cos(w)
    return sg.lfilter([1+alpha*amplitude, c, 1-alpha*amplitude],
                      [1+alpha/amplitude, c, 1-alpha/amplitude], x)


def envelope(x, step=480):
    v = np.pad(x**2, (0, (-len(x)) % step)).reshape(-1, step).mean(1)
    return 10*np.log10(1e-10 + ndi.gaussian_filter1d(v, 3))


def smoothcurve(x, n, step=480):
    return np.interp(np.arange(n)/step-.5, np.arange(len(x)), x)


def process(x, profile):
    """Process mono speech at 48 kHz with the same sample count and default mix as render.py."""
    y = sg.sosfilt(sg.butter(2, profile["highpass_hz"], fs=SAMPLE_RATE,
                            btype='highpass', output='sos'), x)
    for band in profile["eq"]:
        y = peaking_eq(y, *band)
    y *= db(-21-klevel(y))
    env = envelope(y)
    reduction = ndi.gaussian_filter1d(
        np.clip((ndi.maximum_filter1d(env, 7)+17)*.45, 0, profile["compression_max_db"]), 4
    )
    y *= db(-smoothcurve(reduction, len(y)))
    y *= db(profile["voice_level_db"]-klevel(y))
    return y
