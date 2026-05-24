"""One-time camera permission grant + sanity check (run on the MAIN thread).

macOS only shows the camera-permission prompt when the device is opened on the
main thread. The live server opens the camera on a worker thread, so run this
ONCE from the same terminal/app you'll launch the server from, approve the
prompt, and the grant persists for that binary.

    .venv/bin/python tests/cam_check.py
"""
from __future__ import annotations

import cv2

cap = cv2.VideoCapture(0)
if not cap.isOpened():
    print("FAIL: camera did not open. Approve the camera prompt, or grant this")
    print("      terminal/app camera access in System Settings -> Privacy & Security -> Camera.")
    raise SystemExit(1)

ok, frame = cap.read()
cap.release()
if ok:
    print(f"OK: camera works ({frame.shape[1]}x{frame.shape[0]}). The live server can capture now.")
else:
    print("FAIL: camera opened but returned no frame.")
    raise SystemExit(1)
