"""Tests for YouTubeService parsing logic (yt-dlp mocked, no network)."""

from __future__ import annotations

import pytest

from app.core.config import load_config
from app.music.models import Track, TrackSource
from app.music.youtube import ResolveError, YouTubeService


class _FakeYDL:
    def __init__(self, info):
        self._info = info

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=False):
        if self._info is _RAISE:
            raise RuntimeError("boom")
        return self._info


_RAISE = object()


class FakeYouTube(YouTubeService):
    def __init__(self, search_info, stream_info):
        super().__init__(load_config(None, environ={}))
        self._search_info = search_info
        self._stream_info = stream_info

    def _ydl(self, opts):
        if opts.get("extract_flat"):
            return _FakeYDL(self._search_info)
        return _FakeYDL(self._stream_info)


def test_resolve_picks_top_entry():
    yt = FakeYouTube(
        {"entries": [{"id": "vid1", "title": "Song One", "duration": 100}]}, {}
    )
    track = yt.resolve("some query", "alice")
    assert track.video_id == "vid1"
    assert track.title == "Song One"
    assert track.duration == 100
    assert track.source is TrackSource.YOUTUBE
    assert track.requested_by == "alice"


def test_resolve_no_results_raises():
    yt = FakeYouTube({"entries": []}, {})
    with pytest.raises(ResolveError):
        yt.resolve("nothing", "u")


def test_resolve_failure_raises():
    yt = FakeYouTube(_RAISE, {})
    with pytest.raises(ResolveError):
        yt.resolve("q", "u")


def test_stream_url_direct():
    yt = FakeYouTube({}, {"url": "http://direct/stream"})
    track = Track(title="t", source=TrackSource.YOUTUBE, video_id="vid1")
    assert yt.stream_url(track) == "http://direct/stream"


def test_stream_url_falls_back_to_formats():
    yt = FakeYouTube(
        {},
        {"formats": [{"acodec": "none", "url": "http://video"}, {"acodec": "mp4a", "url": "http://audio"}]},
    )
    track = Track(title="t", source=TrackSource.YOUTUBE, video_id="vid1")
    assert yt.stream_url(track) == "http://audio"


def test_stream_url_none_raises():
    yt = FakeYouTube({}, {"formats": []})
    track = Track(title="t", source=TrackSource.YOUTUBE, video_id="vid1")
    with pytest.raises(ResolveError):
        yt.stream_url(track)
