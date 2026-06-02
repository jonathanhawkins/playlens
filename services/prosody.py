"""Lightweight audio prosody from the same mic chunk Whisper transcribes.

Voice carries joy and frustration as much as the face — laughter, sighs, raised
volume, long silences — but Whisper only gives us words, not tone. So a delighted
"haha" and a flat "ha" read identically downstream. This fills that gap with cheap
heuristics over the raw 16 kHz mono float samples, handed to Claude as *corroborating*
signal (clearly labelled approximate — the image + words stay primary).

`analyze()` runs in the transcribe loop on the audio that was already captured, so
it adds no extra capture or model cost.
"""
from __future__ import annotations

import numpy as np

SR = 16_000
_WIN = int(SR * 0.025)   # 25 ms analysis window
_HOP = int(SR * 0.010)   # 10 ms hop
# speech RMS lives roughly in 0.01..0.15; map to 0..1 against this ceiling
_LOUD_CEIL = 0.15
_SILENCE_RMS = 0.010     # below this a frame is "silent"
_VOICED_RMS = 0.020      # above this (and not too noisy) a frame carries voice


def _frame(x: np.ndarray) -> np.ndarray:
    """Slice x into overlapping windows -> (n_frames, _WIN), zero-cost view."""
    if len(x) < _WIN:
        return np.empty((0, _WIN), dtype=np.float32)
    n = 1 + (len(x) - _WIN) // _HOP
    idx = np.arange(_WIN)[None, :] + _HOP * np.arange(n)[:, None]
    return x[idx]


def _norm(v: float, ceil: float) -> float:
    return float(max(0.0, min(1.0, v / ceil)))


def analyze(audio: np.ndarray, sr: int = SR) -> dict:
    """Compact prosody summary for one ~3 s chunk. Returns {} when there's too little audio."""
    if audio is None or len(audio) < int(sr * 0.3):
        return {}
    x = np.asarray(audio, dtype=np.float32).ravel()
    frames = _frame(x)
    if frames.shape[0] == 0:
        return {}

    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-9)
    # zero-crossing rate per frame: high for breathy/unvoiced (sighs, laughter, fricatives)
    zcr = np.mean(np.abs(np.diff(np.signbit(frames), axis=1)), axis=1)

    silent = rms < _SILENCE_RMS
    voiced = rms >= _VOICED_RMS
    silence_ratio = float(np.mean(silent))
    voiced_ratio = float(np.mean(voiced))

    loudness = _norm(float(np.mean(rms[voiced])) if voiced.any() else 0.0, _LOUD_CEIL)
    peak = _norm(float(np.max(rms)), _LOUD_CEIL)
    # dynamics: how much the level swings within the window (steady speech is low,
    # excited/agitated bursts are high) — normalised against its own mean
    dynamics = float(min(1.0, np.std(rms) / (np.mean(rms) + 1e-6)))

    # laughter ~ rhythmic 3..8 Hz bursts of voiced energy. Count rising-edge onsets where a
    # frame jumps well above the local level, and check the rate falls in the laugh band.
    onsets = 0
    floor = max(_VOICED_RMS, float(np.mean(rms)))
    for i in range(1, len(rms)):
        if rms[i] > 1.3 * rms[i - 1] and rms[i] > floor:
            onsets += 1
    dur_s = len(x) / sr
    onset_rate = onsets / dur_s if dur_s > 0 else 0.0
    laughter = bool(3.0 <= onset_rate <= 9.0 and voiced_ratio > 0.25
                    and loudness > 0.25 and float(np.mean(zcr)) > 0.06)

    # sigh ~ a single sustained breathy exhale: one long voiced-ish run, high ZCR (breathy),
    # energy trailing off, and NOT the rhythmic pattern of laughter.
    longest = cur = 0
    for f in (rms >= _SILENCE_RMS):
        cur = cur + 1 if f else 0
        longest = max(longest, cur)
    long_run_s = longest * _HOP / sr
    falling = bool(len(rms) > 4 and float(np.mean(rms[: len(rms) // 2])) >
                   1.25 * float(np.mean(rms[len(rms) // 2:])))
    sigh = bool(not laughter and long_run_s > 0.5 and float(np.mean(zcr)) > 0.12 and falling)

    return {
        "loudness": round(loudness, 2),
        "peak": round(peak, 2),
        "dynamics": round(dynamics, 2),
        "silence_ratio": round(silence_ratio, 2),
        "voiced_ratio": round(voiced_ratio, 2),
        "laughter": laughter,
        "sigh": sigh,
    }
