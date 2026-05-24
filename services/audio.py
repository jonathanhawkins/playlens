"""Microphone capture (sounddevice/PortAudio) into a rolling buffer.

Captures mono 16 kHz audio (what Whisper wants). `take()` returns everything
accumulated since the last call and clears the buffer, so each transcription
cycle processes only fresh audio.
"""
from __future__ import annotations

import threading

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16_000


class AudioBuffer:
    def __init__(self, samplerate: int = SAMPLE_RATE, seconds: float = 8.0) -> None:
        self.samplerate = samplerate
        self.maxlen = int(samplerate * seconds)
        self._buf = np.zeros(0, dtype=np.float32)
        self._lock = threading.Lock()
        self._stream: sd.InputStream | None = None

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        chunk = indata[:, 0].astype(np.float32, copy=True)
        with self._lock:
            self._buf = np.concatenate([self._buf, chunk])[-self.maxlen:]

    def start(self) -> None:
        self._stream = sd.InputStream(
            channels=1, samplerate=self.samplerate, callback=self._callback
        )
        self._stream.start()

    def take(self) -> np.ndarray:
        with self._lock:
            data = self._buf
            self._buf = np.zeros(0, dtype=np.float32)
        return data

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
