"""Canned 'live' feed so the whole pipe runs with no webcam / mic / API keys.

Emits a smooth affect random-walk plus a scripted timeline of beats that
produce good-looking moments. Doubles as the offline backup if venue Wi-Fi or
the webcam misbehaves during the demo.

Run with:  PLAYLENS_MOCK=1 uvicorn server:app --host 0.0.0.0 --port 8765
"""
from __future__ import annotations

import asyncio
import random
import time

import control
import protocol
from aggregator import Aggregator
from bus import Bus
from state import Affect, SessionState

# (t_seconds, target_eng, target_frust, target_joy, transcript_line_or_None)
TIMELINE = [
    (2, 0.65, 0.10, 0.20, "okay let's see what this boss does"),
    (6, 0.55, 0.45, 0.10, "wait, how do I dodge that"),
    (9, 0.30, 0.85, 0.05, "what the hell, that's not fair"),       # frust spike + verbal
    (13, 0.45, 0.55, 0.10, "okay, one more try"),
    (17, 0.80, 0.15, 0.85, "ohh let's go! got him!"),              # joy
    (21, 0.72, 0.10, 0.45, "that felt amazing"),
    (26, 0.25, 0.20, 0.10, "wait, where am I supposed to go"),     # disengagement starts
    (38, 0.20, 0.15, 0.05, "this is kind of confusing honestly"),  # sustained -> disengagement
    (44, 0.55, 0.30, 0.20, "oh, there it is"),
    (49, 0.78, 0.10, 0.45, "nice, okay that's actually cool"),
]


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


async def run_mock(state: SessionState, agg: Aggregator, bus: Bus) -> None:
    # Compress the ring so the ~50s demo spreads its dots around the perimeter
    # instead of clustering at the top (a real session uses the 60-min mapping).
    state.session_ms = 90_000.0
    bus.publish(protocol.status_msg("mock"))

    idx = 0
    teng, tfrust, tjoy = 0.6, 0.1, 0.2
    eng, frust, joy = teng, tfrust, tjoy

    while True:
        if not control.is_running():
            state.start = time.time()  # hold the demo timeline at t=0 until Start
            idx = 0                     # replay the scripted beats on each Start
            await asyncio.sleep(0.1)
            continue
        t = state.now_ms() / 1000.0
        while idx < len(TIMELINE) and t >= TIMELINE[idx][0]:
            _, teng, tfrust, tjoy, line = TIMELINE[idx]
            if line:
                state.add_transcript(line)
                bus.publish(protocol.transcript_msg(line))
                agg.on_transcript(line)
            idx += 1

        eng += (teng - eng) * 0.15 + random.uniform(-0.03, 0.03)
        frust += (tfrust - frust) * 0.15 + random.uniform(-0.03, 0.03)
        joy += (tjoy - joy) * 0.15 + random.uniform(-0.03, 0.03)

        a = Affect(_clamp(eng), _clamp(frust), _clamp(joy), state.now_ms())
        state.set_affect(a)
        bus.publish(protocol.affect_msg(a))
        agg.on_affect(a)

        await asyncio.sleep(0.3)  # ~3 fps — the T5 LCD can't drain 10 fps over TCP without lwip backpressure
