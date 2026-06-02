"""Unit tests for the survey file store (services/surveys.py).

Hermetic: each test points SURVEYS_DIR at a tmp dir, so nothing touches real data.
"""
import pytest

import surveys


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(surveys, "SURVEYS_DIR", tmp_path / "surveys")
    surveys.SURVEYS_DIR.mkdir(parents=True, exist_ok=True)
    return surveys


def test_create_normalizes_and_assigns_ids(store):
    sid = store.create({"title": "T", "questions": [
        {"type": "likert5", "text": "fun?", "required": True},
        {"type": "bogus", "text": "x"},                       # unknown type -> short
    ]})
    qs = store.get(sid)["questions"]
    assert [q["id"] for q in qs] == ["q1", "q2"]
    assert qs[1]["type"] == "short"


def test_traversal_ids_rejected(store):
    for bad in ["../etc/passwd", "..", "20260101T010101-x/../y", "UPPER-bad", "x", ""]:
        assert store.get(bad) is None
        assert store._dir(bad) is None
    assert store.delete("../x") is False


def test_update_keeps_id_and_created_at(store):
    sid = store.create({"title": "A", "questions": [{"id": "q1", "type": "short", "text": "a"}]})
    created = store.get(sid)["created_at"]
    assert store.update(sid, {"title": "B", "questions": [{"id": "q1", "type": "short", "text": "b"}]}) is True
    doc = store.get(sid)
    assert doc["id"] == sid and doc["created_at"] == created and doc["title"] == "B"


def test_update_missing_survey_returns_false(store):
    assert store.update("20990101T000000-nope", {"questions": [{"type": "short", "text": "x"}]}) is False


def test_duplicate_question_ids_deduped(store):
    sid = store.create({"title": "T", "questions": [
        {"id": "q1", "type": "short", "text": "a"},
        {"id": "q1", "type": "short", "text": "b"},            # collision -> de-duped
    ]})
    ids = [q["id"] for q in store.get(sid)["questions"]]
    assert len(set(ids)) == 2


def test_responses_roundtrip_and_count(store):
    sid = store.create({"title": "T", "questions": [{"id": "q1", "type": "short", "text": "a"}]})
    assert store.add_response(sid, {"respondent": "Jo", "session_id": "s1", "answers": {"q1": "hi"}}) is True
    rs = store.list_responses(sid)
    assert len(rs) == 1 and rs[0]["survey_id"] == sid and "submitted_at" in rs[0]
    assert store.list_surveys()[0]["response_count"] == 1


def test_add_response_to_missing_survey_returns_false(store):
    assert store.add_response("20990101T000000-nope", {"answers": {}}) is False


def test_csv_formula_injection_neutralized(store):
    sid = store.create({"title": "=cmd", "questions": [{"id": "q1", "type": "short", "text": "+danger"}]})
    store.add_response(sid, {"respondent": '=HYPERLINK("http://evil")', "answers": {"q1": "@SUM(1)"}})
    store.add_response(sid, {"respondent": "Sam", "answers": {"q1": "ok"}})
    csv_text = store.responses_to_csv(sid)
    assert "'=cmd" in csv_text and "'+danger" in csv_text           # legend cells guarded
    assert "'=HYPERLINK" in csv_text and "'@SUM(1)" in csv_text     # response cells guarded
    assert "'Sam" not in csv_text and "'ok" not in csv_text         # benign values untouched


def test_multi_answer_joined_in_csv(store):
    sid = store.create({"title": "T", "questions": [{"id": "q1", "type": "multi", "text": "x", "options": ["A", "B"]}]})
    store.add_response(sid, {"answers": {"q1": ["A", "B"]}})
    assert "A; B" in store.responses_to_csv(sid)


def test_has_questions_guard():
    assert surveys.has_questions({"questions": [{"type": "short", "text": "a"}]}) is True
    assert surveys.has_questions({"questions": []}) is False
    assert surveys.has_questions({}) is False
    assert surveys.has_questions({"questions": "nope"}) is False
    assert surveys.has_questions(None) is False


def test_csv_safe_handles_leading_whitespace():
    # Excel/Sheets strip leading whitespace before evaluating a formula
    assert surveys._csv_safe("\t=cmd").startswith("'")
    assert surveys._csv_safe("\r-1+1").startswith("'")
    assert surveys._csv_safe("\n@SUM(1)").startswith("'")
    assert surveys._csv_safe("  =evil").startswith("'")
    assert surveys._csv_safe("normal") == "normal"
    assert surveys._csv_safe("") == "" and surveys._csv_safe(None) == ""


def test_csv_guards_client_submitted_at_and_question_id(store):
    # submitted_at is client-supplied (setdefault) and the question id reaches the header row
    sid = store.create({"title": "T", "questions": [{"id": "=q1evil", "type": "short", "text": "a"}]})
    store.add_response(sid, {"submitted_at": "=WEBSERVICE(1)", "respondent": "\t=cmd", "answers": {"=q1evil": "x"}})
    csv_text = store.responses_to_csv(sid)
    assert "'=WEBSERVICE(1)" in csv_text   # client-controlled submitted_at neutralized
    assert "'=q1evil" in csv_text          # question id in the header row neutralized
    assert "'\t=cmd" in csv_text           # leading-tab respondent neutralized
