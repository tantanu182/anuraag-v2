"""Tests for autoplay providers."""

from __future__ import annotations

import random

from app.music.autoplay import LocalAutoplay, NullAutoplay
from app.music.models import TrackSource


def test_null_autoplay_returns_none():
    assert NullAutoplay().next_track() is None


def test_local_autoplay_yields_files(tmp_path):
    (tmp_path / "a.mp3").write_bytes(b"x")
    (tmp_path / "b.m4a").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("ignore me")  # non-audio ignored

    ap = LocalAutoplay(tmp_path, rng=random.Random(0))
    tracks = [ap.next_track(), ap.next_track()]
    titles = {t.title for t in tracks}
    assert titles == {"a", "b"}
    for t in tracks:
        assert t.source is TrackSource.LOCAL
        assert t.is_autoplay is True
        assert t.path is not None


def test_local_autoplay_refills_after_exhaustion(tmp_path):
    (tmp_path / "only.mp3").write_bytes(b"x")
    ap = LocalAutoplay(tmp_path, rng=random.Random(1))
    assert ap.next_track().title == "only"
    # Exhausted, then refills and serves again.
    assert ap.next_track().title == "only"


def test_local_autoplay_missing_dir_returns_none(tmp_path):
    ap = LocalAutoplay(tmp_path / "does-not-exist")
    assert ap.next_track() is None
