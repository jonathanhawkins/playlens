"""In-memory session state for a single PlayLens playtest.

All mutation happens on the asyncio event loop thread. Capture threads
(webcam/audio) only push raw data into thread-safe queues; the loop drains
them and updates state here, so no locking is needed.
"""
from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class Affect:
    eng: float = 0.0
    frust: float = 0.0
    joy: float = 0.0
    ts: int = 0  # ms since session start
    conf: float = 1.0          # Claude's read confidence (0-1); low = down-weight
    face_visible: bool = True  # False when the face is turned away / occluded / out of frame


@dataclass
class Moment:
    id: str
    kind: str  # frust_spike | disengagement | positive | verbal | bookmark
    angle_deg: float
    headline: str
    transcript: str
    ts: int  # ms since session start
    category: str  # Difficulty | Pacing | UX | Tutorial


class SessionState:
    def __init__(self, session_minutes: float = 60.0) -> None:
        self.start = time.time()
        self.session_ms = max(1.0, session_minutes * 60_000.0)
        self.affect = Affect()
        self.moments: list[Moment] = []
        self.transcript_lines: list[str] = []
        self._seq = 0

    def now_ms(self) -> int:
        return int((time.time() - self.start) * 1000)

    def angle_for(self, ts_ms: int) -> float:
        """Map a session timestamp to a ring angle (0deg = start, 360deg = session end)."""
        return max(0.0, min(360.0, (ts_ms / self.session_ms) * 360.0))

    def next_moment_id(self) -> str:
        self._seq += 1
        return f"m_{self._seq:02d}"

    def set_affect(self, a: Affect) -> None:
        self.affect = a

    def add_moment(self, m: Moment) -> None:
        self.moments.append(m)

    def add_transcript(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        self.transcript_lines.append(text)
        if len(self.transcript_lines) > 200:
            self.transcript_lines = self.transcript_lines[-200:]

    def recent_transcript(self, n: int = 4) -> str:
        return " ".join(self.transcript_lines[-n:])
