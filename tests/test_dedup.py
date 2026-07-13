"""Tests for the ViewportDiffer overlap algorithm."""

from __future__ import annotations

from app.wakie.dedup import ViewportDiffer


def _new(differ, keys):
    return differ.diff(keys)


def test_first_poll_primes_and_emits_nothing():
    d = ViewportDiffer()
    assert _new(d, ["a", "b", "c"]) == []  # backlog not replayed


def test_no_change_emits_nothing():
    d = ViewportDiffer()
    _new(d, ["a", "b", "c"])
    assert _new(d, ["a", "b", "c"]) == []


def test_appended_message_is_new():
    d = ViewportDiffer()
    _new(d, ["a", "b", "c"])
    assert _new(d, ["a", "b", "c", "d"]) == [3]


def test_scrolling_window_emits_only_appended_tail():
    d = ViewportDiffer()
    _new(d, ["a", "b", "c"])
    # 'a' scrolled off, 'd' arrived.
    assert _new(d, ["b", "c", "d"]) == [2]


def test_repeated_identical_message_is_emitted_again():
    d = ViewportDiffer()
    _new(d, ["hi"])
    # A genuinely repeated identical message (same content key) appears at the
    # bottom, after the overlap -> must be reported as new (V1 dropped these).
    assert _new(d, ["hi", "skip"]) == [1]
    assert _new(d, ["hi", "skip", "skip"]) == [2]


def test_multiple_appended():
    d = ViewportDiffer()
    _new(d, ["a"])
    assert _new(d, ["a", "b", "c"]) == [1, 2]


def test_full_turnover_emits_all_and_still_advances():
    d = ViewportDiffer()
    _new(d, ["a", "b", "c"])
    # No overlap (burst bigger than window) -> everything is new.
    assert _new(d, ["x", "y", "z"]) == [0, 1, 2]
    # Baseline advanced; a re-read of the same screen is now empty.
    assert _new(d, ["x", "y", "z"]) == []


def test_reset_reprimes():
    d = ViewportDiffer()
    _new(d, ["a", "b"])
    d.reset()
    assert _new(d, ["a", "b", "c"]) == []  # primes again


def test_empty_snapshots():
    d = ViewportDiffer()
    assert _new(d, []) == []
    assert _new(d, []) == []
