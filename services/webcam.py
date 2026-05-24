"""Webcam capture (OpenCV) on a background thread.

Grabs one frame every ~750ms and keeps the last 4, which `mosaic_jpeg()`
composes into a 2x2 grid — a cheap way to give Claude temporal context
(how the player's face changed over ~3s) in a single image.
"""
from __future__ import annotations

import os

# Must be set before cv2 loads. OpenCV cannot request camera authorization from a
# worker thread, so we skip its auth request and rely on a one-time grant done on
# the main thread (see tests/cam_check.py) which macOS then persists per-binary.
os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")

import threading
import time
from collections import deque

import cv2
import numpy as np


class Webcam:
    def __init__(self, index: int = 0, interval: float = 0.75, keep: int = 4,
                 size: tuple[int, int] = (320, 240)) -> None:
        self.index = index
        self.interval = interval
        self.size = size
        self._frames: deque = deque(maxlen=keep)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.ok = False

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        cap = cv2.VideoCapture(self.index)
        if not cap.isOpened():
            print(f"webcam: could not open camera index {self.index}")
            return
        self.ok = True
        last = 0.0
        while not self._stop.is_set():
            ret, frame = cap.read()
            if not ret:
                time.sleep(0.1)
                continue
            now = time.time()
            if now - last >= self.interval:
                last = now
                small = cv2.resize(frame, self.size)
                with self._lock:
                    self._frames.append(small)
            else:
                time.sleep(0.02)
        cap.release()

    def mosaic_jpeg(self) -> bytes | None:
        with self._lock:
            frames = list(self._frames)
        if not frames:
            return None
        while len(frames) < 4:
            frames.append(frames[-1])
        top = np.hstack((frames[0], frames[1]))
        bottom = np.hstack((frames[2], frames[3]))
        grid = np.vstack((top, bottom))
        ok, buf = cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes() if ok else None

    def stop(self) -> None:
        self._stop.set()
