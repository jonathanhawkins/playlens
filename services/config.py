"""Runtime configuration, loaded from services/.env (see .env.example)."""
from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


# Anthropic
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")

# Linear
LINEAR_API_KEY = os.getenv("LINEAR_API_KEY", "")
LINEAR_TEAM_ID = os.getenv("LINEAR_TEAM_ID", "")
LINEAR_PROJECT_ID = os.getenv("LINEAR_PROJECT_ID", "")

# Network
HOST = os.getenv("HOST", "0.0.0.0")
WS_PORT = int(os.getenv("WS_PORT", "9765"))
# Raw TCP newline-JSON port for the Tuya board (its SDK WebSocket client is cloud-locked).
TCP_PORT = int(os.getenv("TCP_PORT", "9766"))

# Capture
WEBCAM_INDEX = int(os.getenv("WEBCAM_INDEX", "0"))
SESSION_MINUTES = float(os.getenv("SESSION_MINUTES", "60"))

# Run the canned demo feed instead of real webcam/mic/Claude.
MOCK = _flag("PLAYLENS_MOCK")

# Trained-model post-correction (Phase 2). When enabled and a model artifact exists,
# the live affect loop runs the local model alongside Claude. MODEL_CORRECT is the
# startup default; it can be toggled at runtime from the /train page.
import os.path as _osp  # noqa: E402

MODEL_PATH = os.getenv("PLAYLENS_MODEL_PATH",
                       _osp.join(_osp.dirname(_osp.abspath(__file__)), "training", "model.json"))
MODEL_CORRECT = _flag("PLAYLENS_MODEL_CORRECT")          # start with correction on?
# How much the model corrects Claude: corrected = (1-blend)*claude + blend*model.
# Default 0.4 = a gentle nudge (mostly Claude). Full replacement (1.0) is only safe once the
# model is trained on real data and clearly beats Claude.
MODEL_BLEND = max(0.0, min(1.0, float(os.getenv("PLAYLENS_MODEL_BLEND", "0.4"))))
