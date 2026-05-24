"""Deterministic checks for the moment-detection heuristics."""
from aggregator import Aggregator
from bus import Bus
from state import Affect, SessionState


def _make() -> tuple[SessionState, Aggregator]:
    s = SessionState(60)
    return s, Aggregator(s, Bus())  # Bus with no subscribers: publish() is a no-op


def _kinds(s: SessionState) -> list[str]:
    return [m.kind for m in s.moments]


def test_frustration_spike():
    s, a = _make()
    a.on_affect(Affect(eng=0.5, frust=0.9, joy=0.1, ts=1000))
    assert "frust_spike" in _kinds(s)
    m = next(m for m in s.moments if m.kind == "frust_spike")
    assert m.category == "Difficulty"
    assert m.headline.startswith("Frustration spike at 0:01")


def test_positive_moment():
    s, a = _make()
    a.on_affect(Affect(eng=0.8, frust=0.1, joy=0.92, ts=2000))
    assert "positive" in _kinds(s)


def test_frustration_dedupes_within_5s():
    s, a = _make()
    a.on_affect(Affect(eng=0.5, frust=0.9, joy=0.1, ts=1000))
    a.on_affect(Affect(eng=0.5, frust=0.95, joy=0.1, ts=3000))  # within 5s window
    assert _kinds(s).count("frust_spike") == 1


def test_disengagement_requires_sustained_10s():
    s, a = _make()
    a.on_affect(Affect(eng=0.2, frust=0.1, joy=0.1, ts=0))
    a.on_affect(Affect(eng=0.25, frust=0.1, joy=0.1, ts=11_000))
    assert "disengagement" in _kinds(s)


def test_no_disengagement_if_engagement_recovers():
    s, a = _make()
    a.on_affect(Affect(eng=0.2, frust=0.1, joy=0.1, ts=0))
    a.on_affect(Affect(eng=0.6, frust=0.1, joy=0.1, ts=3000))   # recovered
    a.on_affect(Affect(eng=0.2, frust=0.1, joy=0.1, ts=12_000))  # dips again, not yet 10s
    assert "disengagement" not in _kinds(s)


def test_verbal_reaction_from_transcript():
    s, a = _make()
    a.on_transcript("what the hell is this nonsense")
    assert "verbal" in _kinds(s)


def test_bookmark_always_emits_even_within_dedupe_window():
    s, a = _make()
    a.on_bookmark(5000)
    a.on_bookmark(6000)  # within 5s but bookmarks are forced
    assert _kinds(s).count("bookmark") == 2


def test_angles_advance_with_time():
    s, a = _make()
    a.on_bookmark(0)
    a.on_bookmark(s.session_ms / 2)  # halfway through session -> ~180deg
    angles = [m.angle_deg for m in s.moments]
    assert angles[0] < angles[1]
    assert 170 <= angles[1] <= 190
