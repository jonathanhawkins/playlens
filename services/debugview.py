"""Shared handles for the /debug view.

Populated by the live pipeline (pipeline.py) and read by the /debug routes in
server.py: the live Webcam (for the preview stream + face box) and the latest
Claude read (the exact mosaic that was sent plus the scores/headline/rationale
it returned). Empty in mock mode — there is no camera and no Claude call there.
"""
from __future__ import annotations

import time
from typing import Any, Optional


class DebugState:
    def __init__(self) -> None:
        self.cam: Any = None                 # webcam.Webcam | None (the live camera)
        self.mosaic: Optional[bytes] = None  # last 2x2 JPEG actually sent to Claude
        self.last: dict = {}                 # last read: eng/frust/joy/headline/rationale/raw
        self.last_ts: float = 0.0            # wall-clock of that read
        self.signals: dict = {}              # latest MediaPipe summary (face/head/body) from the browser
        self.signals_ts: float = 0.0
        self.prosody: dict = {}              # latest audio prosody summary (server-side, from the mic)
        self.prosody_ts: float = 0.0

    def record(self, mosaic: bytes, result: dict) -> None:
        self.mosaic = mosaic
        self.last = result
        self.last_ts = time.time()

    def age_s(self) -> Optional[float]:
        return None if not self.last_ts else round(time.time() - self.last_ts, 1)

    def set_signals(self, d: dict) -> None:
        self.signals = d if isinstance(d, dict) else {}
        self.signals_ts = time.time()

    def fresh_signals(self, max_age: float = 6.0) -> Optional[dict]:
        """The MediaPipe summary if it arrived recently, else None (so Claude falls back to image-only)."""
        if self.signals and self.signals_ts and (time.time() - self.signals_ts) <= max_age:
            return self.signals
        return None

    def signals_age_s(self) -> Optional[float]:
        return None if not self.signals_ts else round(time.time() - self.signals_ts, 1)

    def set_prosody(self, d: dict) -> None:
        self.prosody = d if isinstance(d, dict) else {}
        self.prosody_ts = time.time() if self.prosody else 0.0

    def fresh_prosody(self, max_age: float = 8.0) -> Optional[dict]:
        """The prosody summary if it arrived recently, else None."""
        if self.prosody and self.prosody_ts and (time.time() - self.prosody_ts) <= max_age:
            return self.prosody
        return None

    def prosody_age_s(self) -> Optional[float]:
        return None if not self.prosody_ts else round(time.time() - self.prosody_ts, 1)


debug = DebugState()
