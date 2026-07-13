"""Tests for the MusicController facade."""

from __future__ import annotations

import pytest

from app.core.config import load_config
from app.core.state import BotState
from app.events.event_bus import EventBus
from app.events.music import SongQueued
from app.music.controller import MusicController
from app.music.models import Track, TrackSource
from app.music.player import PlaybackStatus
from app.music.queue import MusicQueue
from app.music.youtube import ResolveError


class FakePlayer:
    def __init__(self):
        self.status_val = PlaybackStatus.IDLE
        self.stopped = False
        self.paused = False
        self.volume = 0

    def play(self, source):
        pass

    def stop(self):
        self.stopped = True

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def set_volume(self, v):
        self.volume = v

    def status(self):
        return self.status_val

    def shutdown(self):
        pass


class FakeResolver:
    def __init__(self, fail=False, duration=0):
        self.fail = fail
        self.duration = duration

    def resolve(self, query, requested_by):
        if self.fail:
            raise ResolveError("nope")
        return Track(
            title=f"result:{query}",
            source=TrackSource.YOUTUBE,
            requested_by=requested_by,
            video_id=query,
            duration=self.duration,
        )

    def stream_url(self, track):
        return "http://x"


def _controller(resolver=None, max_queue=15, max_per_user=10):
    config = load_config(None, environ={})
    bus = EventBus()
    queued: list[SongQueued] = []
    bus.subscribe(SongQueued, queued.append)
    queue = MusicQueue(max_user_size=max_queue, max_per_user=max_per_user)
    player = FakePlayer()
    state = BotState()
    ctrl = MusicController(config, bus, queue, player, resolver or FakeResolver(), state)
    return ctrl, queue, player, state, queued


@pytest.mark.asyncio
async def test_play_queues_and_emits_event():
    ctrl, queue, _, _, queued = _controller()
    reply = await ctrl.play("hello", "alice")
    assert reply.startswith("Added:")  # V1 wording
    assert "result:hello" in reply
    assert len(queued) == 1 and queued[0].requested_by == "alice"


@pytest.mark.asyncio
async def test_play_empty_query_usage():
    ctrl, *_ = _controller()
    assert (await ctrl.play("", "u")).startswith("Usage:")


@pytest.mark.asyncio
async def test_play_resolve_failure_message():
    ctrl, *_ = _controller(resolver=FakeResolver(fail=True))
    assert "Could not find" in await ctrl.play("xyz", "u")


@pytest.mark.asyncio
async def test_play_rejects_too_long_track():
    ctrl, queue, _, _, queued = _controller(resolver=FakeResolver(duration=1200))  # 20 min
    reply = await ctrl.play("epic", "u")
    assert "too long" in reply.lower()
    assert "15:00" in reply  # the configured max (900s)
    assert (await queue.snapshot()).user == ()  # not queued
    assert queued == []


@pytest.mark.asyncio
async def test_play_allows_track_under_limit():
    ctrl, _, _, _, _ = _controller(resolver=FakeResolver(duration=600))  # 10 min
    assert (await ctrl.play("ok", "u")).startswith("Added:")


@pytest.mark.asyncio
async def test_play_allows_unknown_duration():
    # duration 0 = unknown -> allowed (can't determine length)
    ctrl, _, _, _, _ = _controller(resolver=FakeResolver(duration=0))
    assert (await ctrl.play("mystery", "u")).startswith("Added:")


@pytest.mark.asyncio
async def test_play_queue_full_message():
    ctrl, _, _, _, _ = _controller(max_queue=1)
    await ctrl.play("a", "u")
    assert "Queue is full" in await ctrl.play("b", "u")


@pytest.mark.asyncio
async def test_play_per_user_limit_message():
    ctrl, _, _, _, _ = _controller(max_per_user=1)
    await ctrl.play("a", "u")
    assert "already have 1" in await ctrl.play("b", "u")


@pytest.mark.asyncio
async def test_play_duplicate_message():
    ctrl, _, _, _, _ = _controller()
    await ctrl.play("same", "u")
    assert "Already in queue" in await ctrl.play("same", "u")


@pytest.mark.asyncio
async def test_skip_stops_player_when_playing():
    ctrl, queue, player, _, _ = _controller()
    await ctrl.play("a", "u")
    await queue.start_next()  # make it current (requested_by "u")
    reply = await ctrl.skip("u")
    assert player.stopped is True
    assert "Skipped" in reply


@pytest.mark.asyncio
async def test_skip_nothing_playing():
    ctrl, *_ = _controller()
    assert await ctrl.skip("u") == "Nothing playing to skip."


@pytest.mark.asyncio
async def test_skip_denied_for_non_owner():
    ctrl, queue, player, _, _ = _controller()
    await ctrl.play("a", "alice")
    await queue.start_next()
    reply = await ctrl.skip("bob")
    assert player.stopped is False
    assert "songs you added" in reply


@pytest.mark.asyncio
async def test_skip_allowed_for_privileged():
    ctrl, queue, player, _, _ = _controller()
    await ctrl.play("a", "alice")
    await queue.start_next()
    reply = await ctrl.skip("bob", privileged=True)
    assert player.stopped is True
    assert "Skipped" in reply


@pytest.mark.asyncio
async def test_autoplay_skip_denied_for_public_allowed_for_privileged():
    ctrl, queue, player, _, _ = _controller()
    await queue.add_autoplay(
        Track(title="filler", source=TrackSource.LOCAL, path="/x.mp3", is_autoplay=True)
    )
    await queue.start_next()  # autoplay track is current, requested_by ""
    # public user cannot skip autoplay (V1 parity)
    assert "songs you added" in await ctrl.skip("randomuser")
    assert player.stopped is False
    # privileged can
    assert "Skipped" in await ctrl.skip("mod", privileged=True)
    assert player.stopped is True


@pytest.mark.asyncio
async def test_play_next_bumps_to_front():
    ctrl, queue, _, _, _ = _controller()
    await ctrl.play("a", "alice")
    await ctrl.play("b", "bob")
    reply = await ctrl.play_next(2)  # bump 'b' to the front
    assert "Playing next" in reply and "result:b" in reply
    snap = await queue.snapshot()
    assert snap.user[0].title == "result:b"


@pytest.mark.asyncio
async def test_play_next_invalid():
    ctrl, *_ = _controller()
    assert "Invalid" in await ctrl.play_next(9)


@pytest.mark.asyncio
async def test_summary_empty():
    ctrl, *_ = _controller()
    assert "Nothing is playing" in await ctrl.summary()


@pytest.mark.asyncio
async def test_summary_with_current_and_queue():
    ctrl, queue, _, _, _ = _controller()
    await ctrl.play("a", "alice")
    await ctrl.play("b", "bob")
    await queue.start_next()  # 'a' becomes current, 'b' waits
    s = await ctrl.summary()
    assert "result:a" in s          # now playing
    assert "up next" in s.lower()
    assert "result:b" in s          # up next


@pytest.mark.asyncio
async def test_now_playing_and_queue_text():
    ctrl, queue, _, _, _ = _controller()
    await ctrl.play("a", "alice")
    await ctrl.play("b", "bob")
    await queue.start_next()  # a is current
    assert "result:a" in await ctrl.now_playing()
    text = await ctrl.queue_text()
    assert "result:a" in text and "result:b" in text


@pytest.mark.asyncio
async def test_pause_resume_volume():
    ctrl, _, player, state, _ = _controller()
    player.status_val = PlaybackStatus.PLAYING  # something is playing
    assert "Paused" in await ctrl.pause()
    assert state.paused is True
    assert "Already paused" in await ctrl.pause()
    assert "Resumed" in await ctrl.resume()
    assert state.paused is False
    assert await ctrl.set_volume(50) == "Volume: 50%"
    assert state.volume == 50 and player.volume == 50


@pytest.mark.asyncio
async def test_pause_nothing_playing():
    ctrl, *_ = _controller()
    assert await ctrl.pause() == "Nothing playing to pause."


@pytest.mark.asyncio
async def test_remove_and_clear():
    ctrl, _, _, _, _ = _controller()
    await ctrl.play("a", "u")
    assert "Removed" in await ctrl.remove(1, "u")
    assert "Invalid queue number" in await ctrl.remove(1, "u")
    await ctrl.play("b", "u")
    assert "Cleared 1 request(s)" in await ctrl.clear("u")


@pytest.mark.asyncio
async def test_remove_denied_for_non_owner():
    ctrl, _, _, _, _ = _controller()
    await ctrl.play("a", "alice")
    reply = await ctrl.remove(1, "bob")
    assert "songs you added" in reply
    # still in the queue
    assert "result:a" in await ctrl.queue_text()


@pytest.mark.asyncio
async def test_remove_allowed_for_privileged():
    ctrl, _, _, _, _ = _controller()
    await ctrl.play("a", "alice")
    assert "Removed" in await ctrl.remove(1, "bob", privileged=True)
