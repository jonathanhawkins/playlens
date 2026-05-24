"""One-shot probe: grab a webcam mosaic and run it through Claude affect.

    .venv/bin/python tests/affect_probe.py
"""
from __future__ import annotations

import asyncio
import time

from affect import AffectClassifier
from webcam import Webcam


async def main() -> None:
    cam = Webcam(0)
    cam.start()
    for _ in range(60):  # wait up to ~6s for 4 frames
        if cam.mosaic_jpeg():
            break
        await asyncio.sleep(0.1)
    jpeg = cam.mosaic_jpeg()
    if not jpeg:
        print("NO CAMERA FRAMES — likely a macOS camera-permission grant is needed for this process.")
        return
    print(f"mosaic captured: {len(jpeg)} bytes; calling Claude vision...")
    clf = AffectClassifier()
    t = time.time()
    r = await clf.classify(jpeg, "ugh this boss is so cheap")
    print(f"affect in {time.time() - t:.1f}s: {r}")
    cam.stop()


if __name__ == "__main__":
    asyncio.run(main())
