"""File-based store for surveys + their responses.

A survey is one folder under services/surveys/<id>/ holding:
  definition.json  — title, description, result_email, and the questions
  responses.jsonl  — one JSON response per line (the same-machine "save locally" path;
                     remote/portable takers export+email instead, so this may stay empty)

The /survey builder creates/edits definitions; /survey/take renders one and — only when
it reached this server via ?id= — appends a response. Mirrors sessions.py: stdlib only,
synchronous (the server offloads these with asyncio.to_thread), traversal-safe ids.
"""
from __future__ import annotations

import csv
import io
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

SURVEYS_DIR: Path = Path(__file__).resolve().parent / "surveys"
SCHEMA_VERSION = 1

# id = "<UTC %Y%m%dT%H%M%S>-<slug>" — sortable, filesystem-safe, traversal-proof (same as sessions)
_ID_RE = re.compile(r"^[0-9]{8}T[0-9]{6}-[a-z0-9-]+$")

# Question kinds the builder/take pages understand. Anything else falls back to "short".
_QUESTION_TYPES = {"likert5", "nps", "single", "multi", "short", "long", "yesno"}
_CHOICE_TYPES = {"single", "multi"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _csv_safe(v: Any) -> str:
    """Neutralize spreadsheet formula injection. Survey responses come from untrusted takers.
    Excel/Sheets strip leading whitespace before evaluating, so inspect past leading tab/CR/LF/space."""
    s = "" if v is None else str(v)
    return "'" + s if s.lstrip("\t\r\n ")[:1] in ("=", "+", "-", "@") else s


def _slugify(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return (s[:32].strip("-") or "survey")


def _safe(sid: str) -> bool:
    return isinstance(sid, str) and bool(_ID_RE.match(sid))


def _dir(sid: str) -> Optional[Path]:
    return (SURVEYS_DIR / sid) if _safe(sid) else None


def _mint_id(title: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    base = f"{stamp}-{_slugify(title)}"
    sid, i = base, 2
    while (SURVEYS_DIR / sid).exists():
        sid, i = f"{base}-{i}", i + 1
    return sid


def _norm_questions(raw: Any) -> list[dict]:
    """Coerce the builder's question list into a clean, id-stable shape.
    Assigns q1/q2/... when ids are missing and de-dupes collisions (ids are CSV columns)."""
    out: list[dict] = []
    seen: set[str] = set()
    if not isinstance(raw, list):
        return out
    for i, q in enumerate(raw):
        if not isinstance(q, dict):
            continue
        qtype = q.get("type") if q.get("type") in _QUESTION_TYPES else "short"
        qid = str(q.get("id") or "").strip() or f"q{i + 1}"
        while qid in seen:
            qid = f"{qid}-{i + 1}"
        seen.add(qid)
        item: dict = {
            "id": qid,
            "type": qtype,
            "text": str(q.get("text", "")).strip(),
            "required": bool(q.get("required")),
        }
        if qtype in _CHOICE_TYPES:
            opts = q.get("options")
            item["options"] = [str(o).strip() for o in opts if str(o).strip()] if isinstance(opts, list) else []
        out.append(item)
    return out


def _build_doc(sid: str, payload: dict, created_at: str) -> dict:
    payload = payload if isinstance(payload, dict) else {}
    return {
        "schema_version": SCHEMA_VERSION,
        "id": sid,
        "title": str(payload.get("title", "")).strip() or "Untitled survey",
        "description": str(payload.get("description", "")).strip(),
        "result_email": str(payload.get("result_email", "")).strip(),
        "questions": _norm_questions(payload.get("questions")),
        "created_at": created_at,
        "updated_at": _now_iso(),
    }


def has_questions(payload: dict) -> bool:
    """True if the payload defines at least one question — the API rejects empty surveys
    (the builder UI already guards this; this stops stray/scripted calls minting junk folders)."""
    return bool(_norm_questions((payload or {}).get("questions")))


def create(payload: dict) -> str:
    """Mint an id, write definition.json + an empty responses file. Returns the new id."""
    payload = payload if isinstance(payload, dict) else {}
    sid = _mint_id(payload.get("title") or "survey")
    d = SURVEYS_DIR / sid
    d.mkdir(parents=True, exist_ok=True)
    doc = _build_doc(sid, payload, _now_iso())
    (d / "definition.json").write_text(json.dumps(doc, indent=2))
    (d / "responses.jsonl").touch()  # exist up front so appends/reads are simple
    return sid


def get(sid: str) -> Optional[dict]:
    d = _dir(sid)
    if d is None:
        return None
    fp = d / "definition.json"
    if not fp.exists():
        return None
    try:
        return json.loads(fp.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def update(sid: str, payload: dict) -> bool:
    """Rewrite definition.json in place (id and created_at preserved → shared links + responses survive)."""
    d = _dir(sid)
    if d is None or not (d / "definition.json").exists():
        return False
    old = get(sid) or {}
    doc = _build_doc(sid, payload, old.get("created_at") or _now_iso())
    (d / "definition.json").write_text(json.dumps(doc, indent=2))
    return True


def delete(sid: str) -> bool:
    d = _dir(sid)
    if d is None or not d.exists():
        return False
    shutil.rmtree(d, ignore_errors=True)
    return True


def _count_responses(d: Path) -> int:
    fp = d / "responses.jsonl"
    if not fp.exists():
        return 0
    try:
        return sum(1 for line in fp.read_text().splitlines() if line.strip())
    except OSError:
        return 0


def list_surveys() -> list[dict]:
    """Lightweight summaries for the /survey index, newest first."""
    if not SURVEYS_DIR.exists():
        return []
    out = []
    for d in SURVEYS_DIR.iterdir():
        if not d.is_dir():
            continue
        fp = d / "definition.json"
        if not fp.exists():
            continue
        try:
            doc = json.loads(fp.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        out.append({
            "id": doc.get("id", d.name),
            "title": doc.get("title", ""),
            "question_count": len(doc.get("questions", [])),
            "response_count": _count_responses(d),
            "created_at": doc.get("created_at", ""),
            "updated_at": doc.get("updated_at", ""),
        })
    out.sort(key=lambda s: s.get("created_at", ""), reverse=True)
    return out


def add_response(sid: str, response: dict) -> bool:
    """Append one response to responses.jsonl (stamps submitted_at + authoritative survey_id)."""
    d = _dir(sid)
    if d is None or not (d / "definition.json").exists():
        return False
    rec = dict(response) if isinstance(response, dict) else {}
    rec.setdefault("submitted_at", _now_iso())
    rec["survey_id"] = sid
    with open(d / "responses.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    return True


def list_responses(sid: str) -> list[dict]:
    d = _dir(sid)
    if d is None:
        return []
    fp = d / "responses.jsonl"
    if not fp.exists():
        return []
    out = []
    try:
        for line in fp.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    except OSError:
        return []
    return out


def to_json(sid: str) -> Optional[str]:
    """The survey definition, for export."""
    doc = get(sid)
    return json.dumps(doc, indent=2) if doc is not None else None


def responses_to_json(sid: str) -> Optional[str]:
    if get(sid) is None:
        return None
    return json.dumps(list_responses(sid), indent=2)


def responses_to_csv(sid: str) -> Optional[str]:
    """One row per response: metadata columns + one column per question id (multi joined with '; ')."""
    doc = get(sid)
    if doc is None:
        return None
    questions = doc.get("questions", [])
    qids = [q.get("id") for q in questions]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["# playlens survey", doc.get("id", "")])
    w.writerow(["# title", _csv_safe(doc.get("title", ""))])
    for q in questions:  # a legend so a reader knows what each q-column means
        w.writerow([f"# {q.get('id')}", q.get("type", ""), _csv_safe(q.get("text", ""))])
    w.writerow([])
    w.writerow(["submitted_at", "session_id", "respondent"] + [_csv_safe(q) for q in qids])
    for r in list_responses(sid):  # submitted_at is client-supplied (setdefault), so it's guarded too
        ans = r.get("answers") if isinstance(r.get("answers"), dict) else {}
        row = [_csv_safe(r.get("submitted_at", "")), _csv_safe(r.get("session_id", "")), _csv_safe(r.get("respondent", ""))]
        for qid in qids:
            v = ans.get(qid, "")
            if isinstance(v, list):
                v = "; ".join(str(x) for x in v)
            row.append(_csv_safe(v))
        w.writerow(row)
    return buf.getvalue()
