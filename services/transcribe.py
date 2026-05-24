"""Speech-to-text via faster-whisper (base.en, CPU/int8).

The model load (and first-run ~140MB download) happens in the constructor, so
build the Transcriber off the event loop (see pipeline.py).
"""
from __future__ import annotations

import numpy as np

from audio import SAMPLE_RATE


class Transcriber:
    def __init__(self, model: str = "base.en") -> None:
        from faster_whisper import WhisperModel

        self.model = WhisperModel(model, device="cpu", compute_type="int8")

    def transcribe(self, audio: np.ndarray, samplerate: int = SAMPLE_RATE) -> str:
        if audio.size == 0:
            return ""
        segments, _info = self.model.transcribe(
            audio, language="en", vad_filter=True, beam_size=1
        )
        return " ".join(s.text.strip() for s in segments).strip()
