"""Speech-to-text via faster-whisper (base.en, CPU/int8).

The model load (and first-run ~140MB download) happens in the constructor, so
build the Transcriber off the event loop (see pipeline.py).

Whisper hallucinates canned phrases ("thank you for watching", "please subscribe")
on silence/music and emits low-confidence garbage on noise. We drop segments that
look like non-speech — VAD at the front, then per-segment confidence gating and a
blocklist of the classic hallucinations — so the transcript reflects the player.
(Genuine background speech, e.g. a video playing on speakers, is real speech to
Whisper and won't be filtered — use headphones / a quiet mic for that.)
"""
from __future__ import annotations

import re

import numpy as np

from audio import SAMPLE_RATE

# Classic Whisper non-speech hallucinations (normalized: lowercased, punctuation stripped).
_HALLUCINATIONS = {
    "thank you", "thank you very much", "thank you so much", "thanks for watching",
    "thank you for watching", "thanks for watching everyone", "please subscribe",
    "like and subscribe", "subscribe", "thanks for listening", "see you next time",
    "see you in the next video", "bye", "bye bye", "goodbye", "you", "yeah", "okay",
    "ok", "hmm", "mm", "mhm", "uh", "um", "the end", "music", "applause", "silence",
}
_NONALPHA = re.compile(r"[^a-z' ]+")


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", _NONALPHA.sub(" ", text.lower())).strip()


def _is_junk(seg) -> bool:
    """True if a Whisper segment looks like a hallucination / non-speech, not real speech."""
    norm = _normalize(seg.text)
    if not norm or norm in _HALLUCINATIONS:
        return True
    nsp = getattr(seg, "no_speech_prob", 0.0) or 0.0       # P(this is not speech)
    alp = getattr(seg, "avg_logprob", 0.0) or 0.0          # mean token log-prob (confidence)
    cr = getattr(seg, "compression_ratio", 1.0) or 1.0     # high => repetitive garbage
    if nsp > 0.6 and alp < -0.4:
        return True
    if alp < -1.0:
        return True
    if cr > 2.4:
        return True
    return False


class Transcriber:
    def __init__(self, model: str = "base.en") -> None:
        from faster_whisper import WhisperModel

        self.model = WhisperModel(model, device="cpu", compute_type="int8")

    def transcribe(self, audio: np.ndarray, samplerate: int = SAMPLE_RATE) -> str:
        if audio.size == 0:
            return ""
        segments, _info = self.model.transcribe(
            audio, language="en", beam_size=1,
            vad_filter=True, vad_parameters={"min_silence_duration_ms": 500},
            condition_on_previous_text=False,   # one hallucination can't snowball into the next window
        )
        kept = [s.text.strip() for s in segments if not _is_junk(s)]
        return " ".join(kept).strip()
