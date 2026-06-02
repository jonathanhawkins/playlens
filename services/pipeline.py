"""Live capture pipeline: webcam->Claude affect, mic->Whisper transcript.

Started from server.py when PLAYLENS_MOCK is unset. Each loop is independent
and swallows its own errors so a transient camera/API/mic hiccup never kills
the session.
"""
from __future__ import annotations

import asyncio

import calibration
import config
import control
import corrector
import protocol
from aggregator import Aggregator
from bus import Bus
from debugview import debug
from state import Affect, SessionState

AFFECT_PERIOD = 1.0
TRANSCRIBE_PERIOD = 3.0
MIN_AUDIO_SEC = 0.8


async def start_pipeline(state: SessionState, agg: Aggregator, bus: Bus,
                         bg: list[asyncio.Task]) -> None:
    from affect import AffectClassifier
    from webcam import Webcam

    cam = Webcam(config.WEBCAM_INDEX)
    cam.start()
    debug.cam = cam  # expose the live camera to the /debug preview
    classifier = AffectClassifier()

    mic = None
    try:
        from audio import AudioBuffer

        mic = AudioBuffer()
        mic.start()
    except Exception as e:  # no mic / PortAudio issue — run affect-only
        print(f"audio: capture unavailable ({e}); transcription disabled")
        mic = None

    bus.publish(protocol.status_msg("live"))

    async def affect_loop() -> None:
        while True:
            await asyncio.sleep(AFFECT_PERIOD)
            if not control.is_running():
                continue  # paused — skip the Claude call (no credits)
            jpeg = cam.mosaic_jpeg()
            if not jpeg:
                continue
            prev = dict(debug.last) if debug.last else None  # last read, for temporal continuity
            # Snapshot the corroborating features ONCE so the ones we persist are byte-identical
            # to the ones the classifier (the "teacher") actually scored on.
            sig, pro = debug.fresh_signals(), debug.fresh_prosody()
            try:
                # hard ceiling so a hung/slow Claude call can't stall the loop (keeps affect ~1 Hz)
                r = await asyncio.wait_for(
                    classifier.classify(
                        jpeg, state.recent_transcript(3), sig,
                        prev=prev, prosody=pro, neutral=calibration.get_neutral(),
                    ),
                    timeout=12,
                )
            except Exception as e:
                print(f"affect: classify error: {e}")
                continue
            a = Affect(r["eng"], r["frust"], r["joy"], state.now_ms(),
                       r.get("conf", 1.0), r.get("face_visible", True))
            feat = protocol.feat_block(a, sig, pro)
            # Optional Phase-2 post-correction: run the trained local model alongside Claude.
            # Claude's raw scores stay the recorded "teacher" (training integrity); the model's
            # read rides along in feat.model and is shown in /debug + /train.
            corr = corrector.maybe_correct(r, sig, pro)
            if corr:
                r["model"] = corr
                feat["model"] = {"eng": corr["eng"], "frust": corr["frust"],
                                 "joy": corr["joy"], "states": corr["states"]}
            debug.record(jpeg, r)  # feed /debug: the mosaic sent + Claude's read (+ model read)
            state.set_affect(a)
            bus.publish(protocol.affect_msg(a, feat))
            agg.on_affect(a)

    async def transcribe_loop() -> None:
        if mic is None:
            return
        loop = asyncio.get_event_loop()
        from transcribe import Transcriber

        stt = await loop.run_in_executor(None, Transcriber)  # load model off-loop
        while True:
            await asyncio.sleep(TRANSCRIBE_PERIOD)
            if not control.is_running():
                mic.take()  # drain & discard so resume doesn't process a backlog
                continue
            audio = mic.take()
            if audio.size < int(16_000 * MIN_AUDIO_SEC):
                continue
            try:  # prosody from the same chunk Whisper is about to use — no extra capture cost
                import prosody

                debug.set_prosody(prosody.analyze(audio))
            except Exception as e:
                print(f"prosody: error: {e}")
            try:
                text = await loop.run_in_executor(None, stt.transcribe, audio)
            except Exception as e:
                print(f"transcribe: error: {e}")
                continue
            if text:
                state.add_transcript(text)
                bus.publish(protocol.transcript_msg(text))
                agg.on_transcript(text)

    bg.append(asyncio.create_task(affect_loop()))
    bg.append(asyncio.create_task(transcribe_loop()))
