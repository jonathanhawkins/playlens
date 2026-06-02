"""Turn the affect + transcript stream into timestamped 'moments' (PRD 6.2).

A "spike" is an ONSET, not a level: a signal must rise clearly above the player's
own rolling baseline AND be high in absolute terms to fire, and it won't fire again
until it calms back down (hysteresis). This stops a sustained-high stretch from
re-flagging every few seconds — it marks the moment things *changed*, and adapts to
each player (a naturally tense-looking face won't trip it constantly).

  - frustration rises above its baseline (and high) -> frust_spike (+ last transcript)
  - joy rises above its baseline (and high)          -> positive
  - engagement < 0.3 sustained 10s                   -> disengagement
  - transcript matches reaction regex                -> verbal
  - manual bookmark from Tuya                         -> bookmark (always emitted)
Same-kind moments are also deduped within a 5s window as a backstop.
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

# Onset detection per signal: fire when value >= min_abs AND value is at least `rise`
# above the player's rolling baseline; only re-arm once it falls back to `rearm`. Tunable.
SPIKE_CFG = {
    "frust_spike": {"min_abs": 0.55, "rise": 0.18, "rearm": 0.45},
    "positive":    {"min_abs": 0.55, "rise": 0.18, "rearm": 0.45},
}
BASELINE_ALPHA = 0.04          # slow EMA (~25s time constant at 1 Hz) = the player's "normal"

DISENGAGE_THRESH = 0.30
DISENGAGE_SUSTAIN_MS = 10_000
DEDUPE_MS = 5_000
MIN_CONF = 0.35   # below this (or face not visible) a read is treated as "no information"


class Aggregator:
    def __init__(self, state: SessionState, bus: Bus) -> None:
        self.state = state
        self.bus = bus
        self._last_emit: dict[str, int] = {}
        self._diseng_since: int | None = None
        self._baseline: dict[str, float] = {}   # rolling "normal" per signal
        self._armed: dict[str, bool] = {}        # hysteresis: ready to fire?

    def on_affect(self, a: Affect) -> None:
        # An unreliable read (face occluded/turned away, or low confidence) carries no
        # information — don't fire spikes, don't accumulate disengagement, and don't let
        # it poison the rolling baselines. Just hold and wait for a clean frame.
        if not a.face_visible or a.conf < MIN_CONF:
            return
        self._onset("frust_spike", a, a.frust)
        self._onset("positive", a, a.joy)
        if a.eng < DISENGAGE_THRESH:
            if self._diseng_since is None:
                self._diseng_since = a.ts
            elif a.ts - self._diseng_since >= DISENGAGE_SUSTAIN_MS:
                self._emit("disengagement", a.ts, self.state.recent_transcript(2))
                self._diseng_since = None
        else:
            self._diseng_since = None

    def _onset(self, kind: str, a: Affect, value: float) -> None:
        """Fire `kind` on a clear rise above the signal's rolling baseline, with hysteresis."""
        cfg = SPIKE_CFG[kind]
        base = self._baseline.get(kind, value)        # seed with the first sample
        armed = self._armed.get(kind, True)
        rose = value >= cfg["min_abs"] and (value - base) >= cfg["rise"]
        if armed and rose:
            self._emit(kind, a.ts, self.state.recent_transcript(2))
            self._armed[kind] = False                  # one moment per episode
        elif value <= cfg["rearm"]:
            self._armed[kind] = True                   # calmed back down — ready for the next
        self._baseline[kind] = base + BASELINE_ALPHA * (value - base)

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
            headline=KIND_HEADLINE[kind],   # time is shown alongside (recording-relative); not baked in
            transcript=transcript.strip(),
            ts=ts_ms,
            category=KIND_CATEGORY[kind],
        )
        self.state.add_moment(m)
        self.bus.publish(protocol.moment_msg(m))
