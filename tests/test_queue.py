"""Tests for the single-owner music queue."""

from __future__ import annotations

import pytest

from app.music.models import Track, TrackSource
from app.music.queue import MusicQueue, QueueFull, RemoveOutcome


def _t(title, autoplay=False, vid=None):
    return Track(
        title=title,
        source=TrackSource.YOUTUBE,
        requested_by="u" if not autoplay else "",
        video_id=vid or title,
        is_autoplay=autoplay,
    )


@pytest.mark.asyncio
async def test_add_user_returns_position():
    q = MusicQueue()
    assert await q.add_user(_t("a")) == 1
    assert await q.add_user(_t("b")) == 2


@pytest.mark.asyncio
async def test_user_cap_enforced():
    q = MusicQueue(max_user_size=2)
    await q.add_user(_t("a"))
    await q.add_user(_t("b"))
    with pytest.raises(QueueFull):
        await q.add_user(_t("c"))


@pytest.mark.asyncio
async def test_find_duplicate():
    q = MusicQueue()
    await q.add_user(_t("a", vid="x"))
    existing, is_current = await q.find_duplicate(_t("a2", vid="x"))  # same video id
    assert existing is not None and is_current is False
    # current track is also matched
    await q.start_next()
    existing, is_current = await q.find_duplicate(_t("a3", vid="x"))
    assert existing is not None and is_current is True


@pytest.mark.asyncio
async def test_per_user_cap_enforced():
    q = MusicQueue(max_user_size=10, max_per_user=2)
    await q.add_user(_t("a", vid="1"))
    await q.add_user(_t("b", vid="2"))
    with pytest.raises(QueueFull) as exc:
        await q.add_user(_t("c", vid="3"))  # third by same user
    assert "already have 2" in str(exc.value)


@pytest.mark.asyncio
async def test_per_user_cap_is_per_user():
    q = MusicQueue(max_user_size=10, max_per_user=1)
    await q.add_user(Track(title="a", source=TrackSource.YOUTUBE, requested_by="alice", video_id="1"))
    # bob unaffected by alice's usage
    await q.add_user(Track(title="b", source=TrackSource.YOUTUBE, requested_by="bob", video_id="2"))


@pytest.mark.asyncio
async def test_start_next_drains_user_before_autoplay():
    q = MusicQueue()
    await q.add_user(_t("user1"))
    await q.add_autoplay(_t("auto1", autoplay=True))
    first = await q.start_next()
    assert first.title == "user1"
    second = await q.start_next()
    assert second.title == "auto1"
    assert await q.start_next() is None


@pytest.mark.asyncio
async def test_current_is_single_source_of_truth():
    q = MusicQueue()
    await q.add_user(_t("a"))
    started = await q.start_next()
    snap = await q.snapshot()
    assert snap.current is started
    done = await q.finish_current()
    assert done is started
    snap2 = await q.snapshot()
    assert snap2.current is None


@pytest.mark.asyncio
async def test_remove_and_clear():
    q = MusicQueue()
    await q.add_user(_t("a"))
    await q.add_user(_t("b"))
    outcome, removed = await q.remove_at(1)
    assert outcome is RemoveOutcome.REMOVED and removed.title == "a"
    outcome, _ = await q.remove_at(9)
    assert outcome is RemoveOutcome.NOT_FOUND
    await q.clear()
    snap = await q.snapshot()
    assert snap.upcoming == ()


@pytest.mark.asyncio
async def test_remove_ownership_enforced():
    q = MusicQueue()
    await q.add_user(_t("a"))  # requested_by "u"
    outcome, _ = await q.remove_at(1, requester="other")
    assert outcome is RemoveOutcome.NOT_OWNER
    assert len((await q.snapshot()).user) == 1  # not removed

    outcome, _ = await q.remove_at(1, requester="u")
    assert outcome is RemoveOutcome.REMOVED

    await q.add_user(_t("b"))
    outcome, _ = await q.remove_at(1, requester="other", privileged=True)
    assert outcome is RemoveOutcome.REMOVED  # privileged bypasses ownership


@pytest.mark.asyncio
async def test_move_to_front_bumps_user_track():
    q = MusicQueue()
    await q.add_user(_t("a"))
    await q.add_user(_t("b"))
    await q.add_user(_t("c"))
    bumped = await q.move_to_front(3)  # position 3 == c
    assert bumped.title == "c"
    snap = await q.snapshot()
    assert [t.title for t in snap.user] == ["c", "a", "b"]  # plays next after current


@pytest.mark.asyncio
async def test_move_to_front_pulls_autoplay_forward():
    q = MusicQueue()
    await q.add_user(_t("u1"))
    await q.add_autoplay(_t("auto", autoplay=True))
    # upcoming display = [u1, auto]; bump position 2 (autoplay) to the front
    bumped = await q.move_to_front(2)
    assert bumped.title == "auto"
    snap = await q.snapshot()
    assert [t.title for t in snap.user] == ["auto", "u1"]
    assert snap.autoplay == ()


@pytest.mark.asyncio
async def test_move_to_front_invalid_index():
    q = MusicQueue()
    await q.add_user(_t("a"))
    assert await q.move_to_front(5) is None
    assert await q.move_to_front(0) is None


@pytest.mark.asyncio
async def test_snapshot_is_immutable_view():
    q = MusicQueue()
    await q.add_user(_t("a"))
    snap = await q.snapshot()
    assert isinstance(snap.user, tuple)
    await q.add_user(_t("b"))
    # Old snapshot unaffected by later mutation.
    assert len(snap.user) == 1
