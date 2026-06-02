"""Per-player neutral-face reference for affect calibration.

Captured once at the start of a session ("sit relaxed, neutral face") and handed
to Claude as a reference image, so it scores expression RELATIVE to this player's
resting face instead of an absolute scale. A naturally furrowed brow or a flat
affect otherwise skews the raw numbers across players.

Process-global (one session per server, like control/debug state).
"""
from __future__ import annotations

import time
from typing import Optional

_neutral: Optional[bytes] = None   # JPEG of the player's relaxed face crop
_ts: float = 0.0


def set_neutral(jpeg: bytes) -> None:
    global _neutral, _ts
    _neutral = jpeg or None
    _ts = time.time() if _neutral else 0.0


def get_neutral() -> Optional[bytes]:
    return _neutral


def has_neutral() -> bool:
    return _neutral is not None


def age_s() -> Optional[float]:
    return None if not _ts else round(time.time() - _ts, 1)


def clear() -> None:
    global _neutral, _ts
    _neutral, _ts = None, 0.0
