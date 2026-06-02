"""File-based store for saved review sessions.

A session is one folder under services/sessions/<id>/ holding:
  meta.json  — metadata + the affect time-series (samples) + highlights + transcript
  video.<ext> — the recorded screen+face composite (webm or mp4), added by save_video

The /live recording studio POSTs the JSON first (create), then uploads the video; the
/review page reads it back. Timestamps (`t_ms`) are recording-relative (t=0 at record
start), so the saved chart, the highlight seeks, and the video all share one timeline.

Stdlib only — no third-party imports here. The video upload route in server.py needs
python-multipart, but this module is pure file I/O. Synchronous by design (the server
offloads these calls with asyncio.to_thread); fine for a single-host demo tool.
"""
from __future__ import annotations

import csv
import io
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Optional

SESSIONS_DIR: Path = Path(__file__).resolve().parent / "sessions"
# v2 adds an optional per-sample `feat` block (the feature vector the affect model saw),
# captured for the training-data flywheel. v1 sessions lack it and still read fine.
SCHEMA_VERSION = 2
_CHUNK = 1 << 20  # 1 MiB streaming chunk for video uploads

# id = "<UTC %Y%m%dT%H%M%S>-<slug>" — sortable, filesystem-safe, traversal-proof
_ID_RE = re.compile(r"^[0-9]{8}T[0-9]{6}-[a-z0-9-]+$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _csv_safe(v: Any) -> str:
    """Neutralize spreadsheet formula injection: a cell starting with = + - @ is forced to text.
    Session name/domain are operator-typed and transcript/headline are model output, but all are
    free text that ends up in a CSV opened by Excel/Sheets, so guard them."""
    s = "" if v is None else str(v)
    return "'" + s if s.lstrip("\t\r\n ")[:1] in ("=", "+", "-", "@") else s


def _slugify(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return (s[:32].strip("-") or "session")


def _safe(sid: str) -> bool:
    return isinstance(sid, str) and bool(_ID_RE.match(sid))


def _dir(sid: str) -> Optional[Path]:
    return (SESSIONS_DIR / sid) if _safe(sid) else None


def _mint_id(started_at: Any, name: str) -> str:
    dt = None
    if isinstance(started_at, str):
        try:
            dt = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        except ValueError:
            dt = None
    if dt is None:
        dt = datetime.now(timezone.utc)
    stamp = dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S")
    base = f"{stamp}-{_slugify(name)}"
    sid, i = base, 2
    while (SESSIONS_DIR / sid).exists():
        sid, i = f"{base}-{i}", i + 1
    return sid


def _norm_transcript(t: Any) -> list[dict]:
    if isinstance(t, str):
        return [{"t_ms": 0, "text": t}] if t.strip() else []
    if isinstance(t, list):
        return t
    return []


def _video_ext(content_type: Optional[str], filename: Optional[str]) -> str:
    ct = (content_type or "").lower()
    if "mp4" in ct:
        return "mp4"
    if "webm" in ct:
        return "webm"
    fn = (filename or "").lower()
    if fn.endswith(".mp4"):
        return "mp4"
    return "webm"


def create(payload: dict) -> str:
    """Mint an id, write meta.json (video=None). Returns the new session id."""
    payload = payload if isinstance(payload, dict) else {}
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    sid = _mint_id(meta.get("started_at"), meta.get("name") or meta.get("domain") or "session")
    d = SESSIONS_DIR / sid
    d.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema_version": SCHEMA_VERSION,
        "id": sid,
        "meta": meta,
        "samples": payload.get("samples") or [],
        "highlights": payload.get("highlights") or [],
        "transcript": _norm_transcript(payload.get("transcript")),
        "video": None,
        "created_at": _now_iso(),
    }
    (d / "meta.json").write_text(json.dumps(doc, indent=2))
    return sid


def save_video(sid: str, file_obj: BinaryIO, content_type: Optional[str] = None,
               filename: Optional[str] = None, max_bytes: Optional[int] = None) -> Optional[dict]:
    """Stream an uploaded video to disk (chunked — never loads it all into RAM) and
    record it in meta.json. Returns the video sub-dict, or None if the session is unknown."""
    doc = get(sid)
    if doc is None:
        return None
    d = _dir(sid)
    ext = _video_ext(content_type, filename)
    for old in d.glob("video.*"):  # replace any prior upload
        old.unlink(missing_ok=True)
    dst = d / f"video.{ext}"
    try:
        file_obj.seek(0)
    except (OSError, AttributeError):
        pass
    total = 0
    with open(dst, "wb") as out:
        while True:
            chunk = file_obj.read(_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if max_bytes and total > max_bytes:
                out.close()
                dst.unlink(missing_ok=True)
                raise ValueError(f"video exceeds {max_bytes} bytes")
            out.write(chunk)
    mime = content_type or ("video/mp4" if ext == "mp4" else "video/webm")
    doc["video"] = {"filename": dst.name, "mime": mime, "bytes": total}
    doc["updated_at"] = _now_iso()
    (d / "meta.json").write_text(json.dumps(doc, indent=2))
    return doc["video"]


def list_sessions() -> list[dict]:
    """Lightweight summaries for the /review index, newest first."""
    if not SESSIONS_DIR.exists():
        return []
    out = []
    for d in SESSIONS_DIR.iterdir():
        if not d.is_dir():
            continue
        mp = d / "meta.json"
        if not mp.exists():
            continue
        try:
            doc = json.loads(mp.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        meta, vid = doc.get("meta", {}), doc.get("video") or {}
        samples = doc.get("samples", [])
        out.append({
            "id": doc.get("id", d.name),
            "name": meta.get("name", ""),
            "domain": meta.get("domain", ""),
            "started_at": meta.get("started_at", ""),
            "duration_ms": meta.get("duration_ms", 0),
            "n_samples": len(samples),
            "n_highlights": len(doc.get("highlights", [])),
            "has_video": bool(vid),
            "video_bytes": vid.get("bytes", 0),
            "schema_version": doc.get("schema_version", 1),
            "has_feat": any(isinstance(s, dict) and s.get("feat") for s in samples),
        })
    out.sort(key=lambda s: s.get("started_at", ""), reverse=True)
    return out


def get(sid: str) -> Optional[dict]:
    d = _dir(sid)
    if d is None:
        return None
    mp = d / "meta.json"
    if not mp.exists():
        return None
    try:
        return json.loads(mp.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def video_path(sid: str) -> Optional[Path]:
    d = _dir(sid)
    if d is None or not d.exists():
        return None
    vids = sorted(d.glob("video.*"))
    return vids[0] if vids else None


def delete(sid: str) -> bool:
    d = _dir(sid)
    if d is None or not d.exists():
        return False
    shutil.rmtree(d, ignore_errors=True)
    return True


def to_json(sid: str) -> Optional[str]:
    doc = get(sid)
    return json.dumps(doc, indent=2) if doc is not None else None


def to_csv(sid: str) -> Optional[str]:
    """One CSV with a metadata header + a samples section + a highlights section."""
    doc = get(sid)
    if doc is None:
        return None
    buf = io.StringIO()
    w = csv.writer(buf)
    m = doc.get("meta", {})
    w.writerow(["# playlens session", doc.get("id", "")])
    for k in ("name", "domain", "started_at", "duration_ms"):
        w.writerow([f"# {k}", _csv_safe(m.get(k, ""))])
    w.writerow([])
    w.writerow(["# samples"])
    w.writerow(["t_ms", "eng", "frust", "joy"])
    for s in doc.get("samples", []):
        w.writerow([s.get("t_ms"), s.get("eng"), s.get("frust"), s.get("joy")])
    w.writerow([])
    w.writerow(["# highlights"])
    w.writerow(["t_ms", "kind", "category", "headline", "transcript"])
    for h in doc.get("highlights", []):
        w.writerow([h.get("t_ms"), h.get("kind"), h.get("category"), _csv_safe(h.get("headline")), _csv_safe(h.get("transcript"))])
    return buf.getvalue()
