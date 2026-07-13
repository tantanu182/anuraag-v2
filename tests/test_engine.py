"""Tests for the playback engine loop (with fake player/resolver)."""

from __future__ import annotations

import pytest

from app.core.config import load_config
from app.core.state import BotState
from app.events.event_bus import EventBus
from app.events.music import PlaybackFinished, PlaybackStarted, QueueEmpty
from app.music.autoplay import NullAutoplay
from app.music.engine import PlaybackEngine
from app.music.models import Track, TrackSource
from app.music.player import PlaybackStatus
from app.music.queue import MusicQueue


class FakePlayer:
    def __init__(self):
        self._status = PlaybackStatus.IDLE
        self.played: list[str] = []

    def play(self, source):
        self.played.append(source)
        self._status = PlaybackStatus.PLAYING

    def stop(self):
        self._status = PlaybackStatus.IDLE

    def pause(self):
        self._status = PlaybackStatus.PAUSED

    def resume(self):
        self._status = PlaybackStatus.PLAYING

    def set_volume(self, v):
        pass

    def status(self):
        return self._status

    def shutdown(self):
        pass

    def end(self):
        self._status = PlaybackStatus.ENDED


class FakeResolver:
    def resolve(self, query, requested_by):
        return Track(title=query, source=TrackSource.YOUTUBE, requested_by=requested_by, video_id=query)

    def stream_url(self, track):
        return f"http://stream/{track.video_id}"


def _t(title):
    return Track(title=title, source=TrackSource.YOUTUBE, requested_by="u", video_id=title)


def _engine(queue, player, autoplay=None, clock=None, grace=0.0, idle_threshold=1):
    config = load_config(None, environ={})
    bus = EventBus()
    events = {"started": [], "finished": [], "empty": []}
    bus.subscribe(PlaybackStarted, events["started"].append)
    bus.subscribe(PlaybackFinished, events["finished"].append)
    bus.subscribe(QueueEmpty, events["empty"].append)
    eng = PlaybackEngine(
        config, bus, queue, player, FakeResolver(), autoplay or NullAutoplay(),
        BotState(), tick=0.0, grace=grace, idle_threshold=idle_threshold,
        clock=clock or (lambda: 0.0),
    )
    return eng, events


@pytest.mark.asyncio
async def test_starts_next_when_idle():
    q = MusicQueue()
    await q.add_user(_t("song-a"))
    player = FakePlayer()
    eng, events = _engine(q, player)
    await eng._step()
    assert player.played == ["http://stream/song-a"]
    assert [e.title for e in events["started"]] == ["song-a"]


@pytest.mark.asyncio
async def test_advances_when_track_ends():
    q = MusicQueue()
    await q.add_user(_t("a"))
    await q.add_user(_t("b"))
    player = FakePlayer()
    eng, events = _engine(q, player)
    await eng._step()  # start a
    player.end()
    await eng._step()  # finish a, start b
    assert [e.title for e in events["finished"]] == ["a"]
    assert [e.title for e in events["started"]] == ["a", "b"]


@pytest.mark.asyncio
async def test_queue_empty_announced_once():
    q = MusicQueue()
    player = FakePlayer()
    eng, events = _engine(q, player)
    await eng._step()
    await eng._step()
    assert len(events["empty"]) == 1  # not spammed


@pytest.mark.asyncio
async def test_autoplay_used_when_user_queue_empty():
    class OneShotAutoplay:
        def __init__(self):
            self._done = False

        def next_track(self):
            if self._done:
                return None
            self._done = True
            return Track(title="auto", source=TrackSource.LOCAL, path="/x.mp3", is_autoplay=True)

    q = MusicQueue()
    player = FakePlayer()
    eng, events = _engine(q, player, autoplay=OneShotAutoplay())
    await eng._step()
    assert player.played == ["/x.mp3"]
    assert events["started"][0].is_autoplay is True


@pytest.mark.asyncio
async def test_transient_non_active_is_debounced():
    # A brief non-active blip mid-song must NOT end the track; only a sustained
    # non-active run (>= threshold consecutive polls) counts as finished.
    q = MusicQueue()
    await q.add_user(_t("a"))
    await q.add_user(_t("b"))
    player = FakePlayer()
    eng, events = _engine(q, player, idle_threshold=3)
    await eng._step()  # start a
    assert [e.title for e in events["started"]] == ["a"]

    player._status = PlaybackStatus.IDLE  # transient blip
    await eng._step()  # poll 1/3 -> wait
    await eng._step()  # poll 2/3 -> wait
    assert events["finished"] == []  # not finished yet

    player._status = PlaybackStatus.PLAYING  # recovered!
    await eng._step()  # resets the counter
    assert events["finished"] == []
    assert [e.title for e in events["started"]] == ["a"]  # still on 'a'


@pytest.mark.asyncio
async def test_sustained_non_active_finishes_after_threshold():
    q = MusicQueue()
    await q.add_user(_t("a"))
    await q.add_user(_t("b"))
    player = FakePlayer()
    eng, events = _engine(q, player, idle_threshold=3)
    await eng._step()  # start a
    player.end()
    await eng._step()  # 1/3
    await eng._step()  # 2/3
    assert events["finished"] == []
    await eng._step()  # 3/3 -> finish a, start b
    assert [e.title for e in events["finished"]] == ["a"]
    assert [e.title for e in events["started"]] == ["a", "b"]


@pytest.mark.asyncio
async def test_grace_prevents_immediate_re_advance():
    t = [0.0]
    q = MusicQueue()
    await q.add_user(_t("a"))
    await q.add_user(_t("b"))
    player = FakePlayer()
    eng, events = _engine(q, player, clock=lambda: t[0], grace=5.0)
    await eng._step()  # start a, grace_until = 5
    player._status = PlaybackStatus.IDLE  # transient post-start idle
    await eng._step()  # within grace -> must NOT advance
    assert [e.title for e in events["started"]] == ["a"]
    t[0] = 6.0
    await eng._step()  # grace passed -> finish a, start b
    assert [e.title for e in events["started"]] == ["a", "b"]
