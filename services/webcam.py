"""Webcam capture (OpenCV) on a background thread.

Grabs a frame every ~750ms into a small rolling pool. `mosaic_jpeg()` selects
the four most *distinct* recent frames (so Claude sees how the expression
changed, not four near-identical stills), crops each one to the player's face,
and composes a 2x2 grid — temporal context at near-headshot resolution in a
single image. Tiles are numbered 1..4 in capture order so Claude can read the
direction of change (a smile emerging vs. fading are opposite signals).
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

TILE = 256        # px per mosaic tile -> the composed mosaic is 512x512
FACE_PAD = 0.6    # grow the detected face box by this fraction per side (include brow/jaw)
BOX_ALPHA = 0.5   # EMA on the crop box so it tracks the face without jittering per frame

# --- /debug overlay helpers: draw the latest affect read onto the live preview ---
_FONT = cv2.FONT_HERSHEY_SIMPLEX
_EMO = {"eng": (138, 217, 57), "frust": (47, 73, 224), "joy": (78, 193, 242)}  # BGR of the HUD colors
_NAME = {"eng": "ENG", "frust": "FRUST", "joy": "JOY"}


def _otext(img, text, org, color, scale=0.6, thick=2):
    """Text with a black outline so it stays legible over any webcam background."""
    cv2.putText(img, text, org, _FONT, scale, (0, 0, 0), thick + 3, cv2.LINE_AA)
    cv2.putText(img, text, org, _FONT, scale, color, thick, cv2.LINE_AA)


def _dominant(affect):
    vals = {k: (affect.get(k) or 0.0) for k in ("eng", "frust", "joy")}
    k = max(vals, key=vals.get)
    return k, vals[k]


def _draw_affect_overlay(frame, affect, faces):
    """Dominant emotion above each face box, the full ENG/FRUST/JOY read top-left,
    and Claude's headline along the bottom."""
    dk, dv = _dominant(affect)
    for (x, y, w, h) in faces:
        ly = y - 10 if y > 26 else y + h + 24
        _otext(frame, f"{_NAME[dk]} {int(round(dv * 100))}%", (x, ly), _EMO[dk], 0.7, 2)
    yy = 22
    for k in ("eng", "frust", "joy"):
        _otext(frame, f"{_NAME[k]} {int(round((affect.get(k) or 0.0) * 100))}", (10, yy), _EMO[k], 0.6, 2)
        yy += 22
    head = (affect.get("headline") or "").strip()
    if head:
        _otext(frame, head[:46], (10, frame.shape[0] - 12), (235, 235, 240), 0.55, 1)


def _signature(frame: np.ndarray) -> np.ndarray:
    """Tiny grayscale fingerprint for cheap frame-to-frame distance."""
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (16, 16)).astype(np.float32).ravel()


class Webcam:
    def __init__(self, index: int = 0, interval: float = 0.75, keep: int = 8,
                 cap_w: int = 480) -> None:
        self.index = index
        self.interval = interval
        self.cap_w = cap_w
        # Pool is larger than the 4 tiles we send so we can pick the most distinct ones.
        self._frames: deque = deque(maxlen=keep)   # (frame_bgr, capture_time)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.ok = False
        self._box: tuple[float, float, float] | None = None  # smoothed (cx, cy, half) face crop
        self._last_box_detect = 0.0
        # --- /debug preview extras (do NOT affect the mosaic Claude classifies) ---
        self._latest = None             # most recent frame, downscaled, for live preview
        self._last_faces: list = []     # cached face boxes (throttled detection)
        self._last_detect = 0.0
        try:
            self._cascade = cv2.CascadeClassifier(
                cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
            if self._cascade.empty():
                self._cascade = None
        except Exception:
            self._cascade = None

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
        last_pv = 0.0
        while not self._stop.is_set():
            ret, frame = cap.read()
            if not ret:
                time.sleep(0.1)
                continue
            now = time.time()
            h, w = frame.shape[:2]
            # smooth live preview for /debug: latest frame at ~15fps, aspect preserved
            if now - last_pv >= 1 / 15:
                last_pv = now
                pw = 480
                pv = cv2.resize(frame, (pw, max(1, int(h * pw / w))))
                with self._lock:
                    self._latest = pv
            if now - last >= self.interval:
                last = now
                # keep more pixels than the old 320x240 so the face crop has real detail
                store = cv2.resize(frame, (self.cap_w, max(1, int(h * self.cap_w / w))))
                self._track_face(store, now)
                with self._lock:
                    self._frames.append((store, now))
            else:
                time.sleep(0.005)
        cap.release()

    def _track_face(self, frame: np.ndarray, now: float) -> None:
        """Throttled face detect on the stored frame; EMA-smooth a padded square crop box."""
        if self._cascade is None or now - self._last_box_detect < 0.4:
            return
        self._last_box_detect = now
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = self._cascade.detectMultiScale(gray, 1.2, 5, minSize=(60, 60))
        if len(faces) == 0:
            return
        fx, fy, fw, fh = max(faces, key=lambda f: f[2] * f[3])  # the largest face wins
        cx, cy = fx + fw / 2.0, fy + fh / 2.0
        half = max(fw, fh) / 2.0 * (1.0 + FACE_PAD)
        if self._box is None:
            self._box = (cx, cy, half)
        else:
            ox, oy, oh = self._box
            a = BOX_ALPHA
            self._box = (ox + a * (cx - ox), oy + a * (cy - oy), oh + a * (half - oh))

    @staticmethod
    def _crop_square(frame: np.ndarray, box, out: int = TILE) -> np.ndarray:
        """Crop a square around `box` (cx, cy, half), clamped inside the frame, resized to out x out.
        Falls back to a center square when no face has been located yet."""
        h, w = frame.shape[:2]
        if box is None:
            half = min(h, w) / 2.0
            cx, cy = w / 2.0, h / 2.0
        else:
            cx, cy, half = box
        half = max(20.0, min(half, min(h, w) / 2.0))
        x0, y0 = int(cx - half), int(cy - half)
        x1, y1 = int(cx + half), int(cy + half)
        # shift the box back inside the frame rather than letting it clip to a non-square
        if x0 < 0:
            x1 -= x0; x0 = 0
        if y0 < 0:
            y1 -= y0; y0 = 0
        if x1 > w:
            x0 -= (x1 - w); x1 = w
        if y1 > h:
            y0 -= (y1 - h); y1 = h
        x0, y0 = max(0, x0), max(0, y0)
        crop = frame[y0:y1, x0:x1]
        if crop.size == 0:
            crop = frame
        return cv2.resize(crop, (out, out))

    def _select_distinct(self, pool: list, k: int = 4) -> list:
        """Farthest-point pick of the k most visually distinct frames, then re-sort by time
        so the mosaic still reads left-to-right / top-to-bottom in capture order."""
        if len(pool) <= k:
            chosen = list(range(len(pool)))
        else:
            sigs = [_signature(f) for f, _ in pool]
            chosen = [len(pool) - 1]  # always anchor on the newest frame
            while len(chosen) < k:
                best, best_d = -1, -1.0
                for i in range(len(pool)):
                    if i in chosen:
                        continue
                    d = min(float(np.abs(sigs[i] - sigs[j]).mean()) for j in chosen)
                    if d > best_d:
                        best_d, best = d, i
                chosen.append(best)
        chosen.sort(key=lambda i: pool[i][1])
        return [pool[i][0] for i in chosen]

    def mosaic_jpeg(self) -> bytes | None:
        with self._lock:
            pool = list(self._frames)
            box = self._box
        if not pool:
            return None
        frames = self._select_distinct(pool, 4)
        while len(frames) < 4:
            frames.append(frames[-1])
        tiles = []
        for i, f in enumerate(frames):
            tile = self._crop_square(f, box)
            _otext(tile, str(i + 1), (8, 28), (235, 235, 240), 0.8, 2)  # capture-order label
            tiles.append(tile)
        top = np.hstack((tiles[0], tiles[1]))
        bottom = np.hstack((tiles[2], tiles[3]))
        grid = np.vstack((top, bottom))
        ok, buf = cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return buf.tobytes() if ok else None

    def face_crop_jpeg(self) -> bytes | None:
        """A single face crop of the most recent frame — used to capture the neutral
        calibration reference (see calibration.py)."""
        with self._lock:
            pool = list(self._frames)
            box = self._box
        if not pool:
            return None
        crop = self._crop_square(pool[-1][0], box, out=TILE)
        ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return buf.tobytes() if ok else None

    def latest_jpeg(self, box: bool = True, affect: dict | None = None) -> bytes | None:
        """Most recent frame as JPEG. The green box is a 'camera locked onto a face'
        indicator; when `affect` is supplied, Claude's latest read is drawn on too
        (dominant emotion on the box, full ENG/FRUST/JOY breakdown, headline). Claude
        vision on the mosaic — not the box — computes the scores."""
        with self._lock:
            frame = None if self._latest is None else self._latest.copy()
        if frame is None:
            return None
        if box and self._cascade is not None:
            now = time.time()
            if now - self._last_detect >= 0.2:  # throttle detection to ~5 Hz
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                found = self._cascade.detectMultiScale(gray, 1.2, 5, minSize=(60, 60))
                self._last_faces = list(found)
                self._last_detect = now
            for (x, y, w, h) in self._last_faces:
                cv2.rectangle(frame, (x, y), (x + w, y + h), (138, 217, 57), 2)  # #39d98a (BGR)
            if affect:
                _draw_affect_overlay(frame, affect, self._last_faces)
            elif self._last_faces:
                x, y, _w, _h = self._last_faces[0]
                _otext(frame, "face", (x, max(16, y - 8)), (138, 217, 57), 0.55, 1)
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return buf.tobytes() if ok else None

    def stop(self) -> None:
        self._stop.set()
