"""Affect classification via Claude vision.

Sends a 2x2 face mosaic (tiles cropped to the face, numbered 1->4 in time order)
plus the last few seconds of transcript, optional on-device measurements
(MediaPipe blendshapes / pose, audio prosody), an optional per-player neutral
reference image, and the previous read for continuity — and asks for a compact
JSON affect estimate. Runs every ~1s from the pipeline.
"""
from __future__ import annotations

import base64
import json
import re

import config

SYSTEM = (
    "You are an affect sensor for a video-game playtest. You receive a 2x2 mosaic of four "
    "webcam frames of a single player's face, each cropped to the face and NUMBERED 1-4 in "
    "chronological capture order (top-left=1, top-right=2, bottom-left=3, bottom-right=4) "
    "spanning ~3 seconds — so 1->4 shows the DIRECTION of change (a smile forming vs. fading "
    "are opposite signals). You may also receive: a separate neutral reference image of THIS "
    "player's relaxed resting face (score expression RELATIVE to it — some people rest with a "
    "furrowed brow or a flat face); an optional transcript of what they just said; objective "
    "on-device measurements (MediaPipe face blendshapes, head pose, body posture, and audio "
    "prosody) over the same window; and your own previous read ~1s ago. Weigh the measurements "
    "and prior read as corroborating signal, but the current image is primary.\n\n"
    "DISTINGUISH CONCENTRATION FROM FRUSTRATION. A furrowed brow, narrowed eyes, a fixed stare, "
    "or leaning in while focused is ENGAGEMENT, not frustration — and concentration is sustained "
    "and still. Frustration is punctuated and dynamic: a sudden scowl, a sigh, head-shaking, jaw "
    "clenching, eye-rolling, hands thrown up or to the face, or exasperated/negative speech.\n"
    "DISTINGUISH GENUINE JOY FROM A SOCIAL SMILE. Real enjoyment is a Duchenne smile — the cheeks "
    "raise and the eyes crinkle (orbicularis oculi), not just the mouth corners. A mouth-only "
    "smile, smirk, or grimace is NOT high joy. Laughter in the prosody is strong joy evidence.\n"
    "A calm, neutral, or merely thinking face reads LOW on both frustration and joy. Most ordinary "
    "play is moderate engagement with low frustration and low joy; reserve high values for "
    "genuinely expressive moments.\n\n"
    "SCALE ANCHORS (each 0.0-1.0):\n"
    "  engagement: 0.2 = looking away / disengaged; 0.5 = ordinary attentive play; "
    "0.8 = leaning in, locked on, reacting.\n"
    "  frustration: 0.3 = a flicker of a furrow; 0.5 = a clear frown or brow-lower; "
    "0.8 = scowl + sigh/head-shake or an audible complaint.\n"
    "  joy: 0.3 = faint pleased look; 0.5 = clear smile; 0.8 = broad Duchenne smile, laughter, or "
    "a delighted exclamation.\n\n"
    "If the face is turned away, occluded (hand/controller), or out of frame, set face_visible "
    "false, lower confidence, and do NOT guess high scores. confidence reflects how clearly you "
    "can read this face right now.\n\n"
    "Respond with ONLY a JSON object, no prose, no code fence:\n"
    '{"engagement": 0.0-1.0, "frustration": 0.0-1.0, "joy": 0.0-1.0, '
    '"confidence": 0.0-1.0, "face_visible": true/false, '
    '"headline": "<=6 word summary", '
    '"rationale": "one short sentence naming the visible facial/postural/vocal cues that drove these scores"}'
)

PROMPT = (
    "Current ~3s window — tiles 1->4 are chronological.\n"
    "Player transcript (last few seconds): {transcript}\n"
    "Classify the affect now."
)

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


def _clamp(x: object, default: float = 0.0) -> float:
    try:
        return max(0.0, min(1.0, float(x)))
    except (TypeError, ValueError):
        return default


def _as_bool(x: object, default: bool = True) -> bool:
    if isinstance(x, bool):
        return x
    if isinstance(x, str):
        return x.strip().lower() not in ("false", "no", "0", "")
    if x is None:
        return default
    return bool(x)


def parse_affect(text: str) -> dict:
    empty = {"eng": 0.0, "frust": 0.0, "joy": 0.0, "conf": 0.0,
             "face_visible": False, "headline": "", "rationale": ""}
    m = _JSON_RE.search(text or "")
    if not m:
        return dict(empty)
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return dict(empty)
    return {
        "eng": _clamp(d.get("engagement")),
        "frust": _clamp(d.get("frustration")),
        "joy": _clamp(d.get("joy")),
        # if the model omits confidence, assume it was reasonably sure rather than zeroing it out
        "conf": _clamp(d.get("confidence"), default=0.7) if d.get("confidence") is not None else 0.7,
        "face_visible": _as_bool(d.get("face_visible"), default=True),
        "headline": str(d.get("headline", ""))[:60],
        "rationale": str(d.get("rationale", ""))[:200],
    }


def format_signals(signals: dict | None) -> str:
    """Render the browser's MediaPipe summary into a compact text block for the prompt.
    Returns '' when there's nothing usable, so the caller can omit it cleanly."""
    if not isinstance(signals, dict) or not signals:
        return ""
    lines = ["Objective on-device measurements over the same ~3s (MediaPipe, 0-1 unless noted):"]
    face = signals.get("face")
    if isinstance(face, dict) and face:
        parts = []
        for k, v in list(face.items())[:12]:
            try:
                if isinstance(v, dict):
                    parts.append(f"{k} peak {float(v.get('peak', 0)):.2f}/avg {float(v.get('mean', 0)):.2f}")
                else:
                    parts.append(f"{k} {float(v):.2f}")
            except (TypeError, ValueError):
                continue
        if parts:
            lines.append("  face: " + ", ".join(parts))
    head = signals.get("head")
    if isinstance(head, dict) and head:
        try:
            lines.append(f"  head pose: yaw {float(head.get('yaw', 0)):+.0f}°, "
                         f"pitch {float(head.get('pitch', 0)):+.0f}°, roll {float(head.get('roll', 0)):+.0f}°")
        except (TypeError, ValueError):
            pass
    blinks = signals.get("blinks")
    if isinstance(blinks, (int, float)):
        lines.append(f"  blinks in window: {int(blinks)}")
    body = signals.get("body")
    if isinstance(body, str) and body.strip():
        lines.append("  body posture: " + body.strip()[:120])
    gesture = signals.get("gesture")
    hands = signals.get("hands")
    if (isinstance(hands, (int, float)) and hands) or (isinstance(gesture, str) and gesture and gesture != "none"):
        hc = int(hands) if isinstance(hands, (int, float)) else 0
        gname = (gesture or "none").replace("_", " ")
        lines.append(f"  hands: {hc} visible, gesture: {gname}")
    return "\n".join(lines) if len(lines) > 1 else ""


def format_prosody(p: dict | None) -> str:
    """Render the audio prosody summary (approximate heuristics) for the prompt."""
    if not isinstance(p, dict) or not p:
        return ""
    bits = []
    if "loudness" in p:
        bits.append(f"loudness {float(p['loudness']):.2f}")
    if "peak" in p:
        bits.append(f"peak {float(p['peak']):.2f}")
    if "dynamics" in p:
        bits.append(f"dynamics {float(p['dynamics']):.2f}")
    if "silence_ratio" in p:
        bits.append(f"silence {float(p['silence_ratio']):.2f}")
    flags = []
    if p.get("laughter"):
        flags.append("laughter likely")
    if p.get("sigh"):
        flags.append("sigh/exhale likely")
    if not bits and not flags:
        return ""
    line = "Audio prosody over the same window (approximate, 0-1): " + ", ".join(bits)
    if flags:
        line += " — " + ", ".join(flags)
    return line


def format_prev(prev: dict | None) -> str:
    """One-line reminder of the previous read, for temporal continuity."""
    if not isinstance(prev, dict) or not prev:
        return ""
    try:
        eng, frust, joy = float(prev.get("eng", 0)), float(prev.get("frust", 0)), float(prev.get("joy", 0))
    except (TypeError, ValueError):
        return ""
    head = str(prev.get("headline", "")).strip()
    tail = f' ("{head}")' if head else ""
    return f"Your previous read ~1s ago: engagement {eng:.2f}, frustration {frust:.2f}, joy {joy:.2f}{tail}."


def _img_block(jpeg_bytes: bytes) -> dict:
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": base64.standard_b64encode(jpeg_bytes).decode(),
        },
    }


class AffectClassifier:
    def __init__(self) -> None:
        from anthropic import AsyncAnthropic

        # Tight timeout + minimal retries: a hung request must fail fast so the ~1 Hz
        # affect loop keeps flowing instead of stalling for minutes on one bad call.
        self.client = AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY, timeout=10.0, max_retries=1)
        self.model = config.ANTHROPIC_MODEL

    async def classify(self, jpeg_bytes: bytes, transcript: str, signals: dict | None = None,
                       prev: dict | None = None, prosody: dict | None = None,
                       neutral: bytes | None = None) -> dict:
        content: list = []
        if neutral:
            content.append(_img_block(neutral))
            content.append({"type": "text",
                            "text": "Reference image above: THIS player's relaxed, neutral resting "
                                    "face. Score the mosaic below RELATIVE to it."})
        content.append(_img_block(jpeg_bytes))

        user_text = PROMPT.format(transcript=transcript or "(silence)")
        for block in (format_signals(signals), format_prosody(prosody), format_prev(prev)):
            if block:
                user_text += "\n\n" + block
        content.append({"type": "text", "text": user_text})

        msg = await self.client.messages.create(
            model=self.model,
            max_tokens=300,
            system=SYSTEM,
            messages=[{"role": "user", "content": content}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        result = parse_affect(text)
        result["raw"] = (text or "").strip()[:500]  # for the /debug view
        return result
