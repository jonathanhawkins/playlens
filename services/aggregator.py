"""Turn the affect + transcript stream into timestamped 'moments' (PRD 6.2).

Heuristics:
  - engagement < 0.3 sustained 10s  -> disengagement
  - frustration > 0.7 spike          -> frust_spike (+ last transcript)
  - joy > 0.7                        -> positive
  - transcript matches reaction regex-> verbal
  - manual bookmark from Tuya        -> bookmark (always emitted)
Moments of the same kind are deduped within a 5s window.
"""
from __future__ import annotations

import re

import protocol
from bus import Bus
from state import Affect, Moment, SessionState

VERBAL_RE = re.compile(
    r"(wtf|what the hell|this is broken|it'?s broken|bullshit|"
    r"are you kidding|so stupid|hate this|why won'?t|come on|oh come on|ugh)",
    re.IGNORECASE,
)

KIND_CATEGORY = {
    "frust_spike": "Difficulty",
    "disengagement": "Pacing",
    "positive": "UX",
    "verbal": "UX",
    "bookmark": "UX",
}

KIND_HEADLINE = {
    "frust_spike": "Frustration spike",
    "disengagement": "Disengagement",
    "positive": "Positive moment",
    "verbal": "Strong verbal reaction",
    "bookmark": "Designer-flagged",
}

FRUST_THRESH = 0.70
JOY_THRESH = 0.70
DISENGAGE_THRESH = 0.30
DISENGAGE_SUSTAIN_MS = 10_000
DEDUPE_MS = 5_000


def _mmss(ts_ms: int) -> str:
    s = max(0, ts_ms) // 1000
    return f"{s // 60}:{s % 60:02d}"


class Aggregator:
    def __init__(self, state: SessionState, bus: Bus) -> None:
        self.state = state
        self.bus = bus
        self._last_emit: dict[str, int] = {}
        self._diseng_since: int | None = None

    def on_affect(self, a: Affect) -> None:
        if a.frust >= FRUST_THRESH:
            self._emit("frust_spike", a.ts, self.state.recent_transcript(2))
        if a.joy >= JOY_THRESH:
            self._emit("positive", a.ts, self.state.recent_transcript(2))
        if a.eng < DISENGAGE_THRESH:
            if self._diseng_since is None:
                self._diseng_since = a.ts
            elif a.ts - self._diseng_since >= DISENGAGE_SUSTAIN_MS:
                self._emit("disengagement", a.ts, self.state.recent_transcript(2))
                self._diseng_since = None
        else:
            self._diseng_since = None

    def on_transcript(self, text: str) -> None:
        if VERBAL_RE.search(text):
            self._emit("verbal", self.state.now_ms(), text)

    def on_bookmark(self, ts_ms: int | None = None) -> None:
        ts = self.state.now_ms() if ts_ms is None else int(ts_ms)
        self._emit("bookmark", ts, self.state.recent_transcript(2), force=True)

    def _emit(self, kind: str, ts_ms: int, transcript: str, force: bool = False) -> None:
        last = self._last_emit.get(kind)
        if not force and last is not None and ts_ms - last < DEDUPE_MS:
            return
        self._last_emit[kind] = ts_ms
        m = Moment(
            id=self.state.next_moment_id(),
            kind=kind,
            angle_deg=self.state.angle_for(ts_ms),
            headline=f"{KIND_HEADLINE[kind]} at {_mmss(ts_ms)}",
            transcript=transcript.strip(),
            ts=ts_ms,
            category=KIND_CATEGORY[kind],
        )
        self.state.add_moment(m)
        self.bus.publish(protocol.moment_msg(m))
