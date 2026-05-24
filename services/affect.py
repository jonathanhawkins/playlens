"""Affect classification via Claude vision.

Sends a 2x2 face mosaic + the last few seconds of transcript and asks for a
compact JSON affect estimate. Runs every ~3s from the pipeline.
"""
from __future__ import annotations

import base64
import json
import re

import config

SYSTEM = (
    "You are an affect sensor for a video-game playtest. You receive a 2x2 mosaic "
    "of four webcam frames of a single player's face captured over ~3 seconds, plus "
    "an optional transcript of what they just said. Estimate the player's emotional "
    "state. Respond with ONLY a JSON object, no prose, no code fence:\n"
    '{"engagement": 0.0-1.0, "frustration": 0.0-1.0, "joy": 0.0-1.0, '
    '"headline": "<=6 word summary"}'
)

PROMPT = "Player transcript (last few seconds): {transcript}\nClassify the affect now."

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


def _clamp(x: object) -> float:
    try:
        return max(0.0, min(1.0, float(x)))
    except (TypeError, ValueError):
        return 0.0


def parse_affect(text: str) -> dict:
    m = _JSON_RE.search(text or "")
    if not m:
        return {"eng": 0.0, "frust": 0.0, "joy": 0.0, "headline": ""}
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"eng": 0.0, "frust": 0.0, "joy": 0.0, "headline": ""}
    return {
        "eng": _clamp(d.get("engagement")),
        "frust": _clamp(d.get("frustration")),
        "joy": _clamp(d.get("joy")),
        "headline": str(d.get("headline", ""))[:60],
    }


class AffectClassifier:
    def __init__(self) -> None:
        from anthropic import AsyncAnthropic

        self.client = AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY)
        self.model = config.ANTHROPIC_MODEL

    async def classify(self, jpeg_bytes: bytes, transcript: str) -> dict:
        b64 = base64.standard_b64encode(jpeg_bytes).decode()
        msg = await self.client.messages.create(
            model=self.model,
            max_tokens=200,
            system=SYSTEM,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/jpeg",
                                "data": b64,
                            },
                        },
                        {"type": "text", "text": PROMPT.format(transcript=transcript or "(silence)")},
                    ],
                }
            ],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        return parse_affect(text)
