"""Dependency-injection composition root.

:func:`build_container` wires the entire object graph and returns a
:class:`Container` of shared singletons. This is the one place allowed to know
every concrete class; feature modules never construct their collaborators or
import each other — they receive what they need here and meet at the Event Bus.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.commands.dispatcher import CommandDispatcher
from app.commands.handlers import build_registry
from app.commands.registry import CommandRegistry
from app.core.config import AppConfig
from app.core.state import BotState
from app.events.event_bus import EventBus
from app.music.autoplay import AutoplayProvider, LocalAutoplay, NullAutoplay
from app.music.controller import MusicController
from app.music.engine import PlaybackEngine
from app.music.player import Player, VlcAudioPlayer
from app.music.queue import MusicQueue
from app.music.youtube import YouTubeService
from app.services.ai import build_llm_client
from app.services.ai.interfaces import LLMClient
from app.services.moderation import ModerationPolicy
from app.services.notifications import NotificationService
from app.wakie.device_session import DeviceSession
from app.wakie.reader import MessageReader
from app.wakie.sender import MessageSender


@dataclass(frozen=True, slots=True)
class Container:
    """Holds the wired application singletons (grows one field per milestone)."""

    config: AppConfig
    bus: EventBus
    state: BotState
    device: DeviceSession
    reader: MessageReader
    sender: MessageSender
    registry: CommandRegistry
    dispatcher: CommandDispatcher
    # music subsystem
    queue: MusicQueue
    player: Player
    engine: PlaybackEngine
    music: MusicController
    # services
    notifications: NotificationService
    llm: LLMClient


def _build_autoplay(config: AppConfig) -> AutoplayProvider:
    if config.music.autoplay.lower() == "local":
        return LocalAutoplay(config.music.songs_dir)
    return NullAutoplay()


def build_container(config: AppConfig, *, dry_run: bool = False) -> Container:
    """Construct and wire the whole bot.

    Pipeline: reader → dispatcher → handlers → (music controller / sender). The
    playback engine advances the queue independently. When ``dry_run`` is True the
    sender logs replies instead of posting them.
    """
    bus = EventBus()
    state = BotState(volume=config.audio.default_volume)

    # wakie I/O
    device = DeviceSession(config, bus)
    reader = MessageReader(config, bus, device)
    sender = MessageSender(config, bus, device, dry_run=dry_run)

    # music subsystem
    queue = MusicQueue(
        max_user_size=config.music.max_queue_size,
        max_per_user=config.music.max_per_user,
    )
    player: Player = VlcAudioPlayer(config.audio)
    resolver = YouTubeService(config)
    autoplay = _build_autoplay(config)
    engine = PlaybackEngine(config, bus, queue, player, resolver, autoplay, state)
    music = MusicController(config, bus, queue, player, resolver, state)

    # services
    llm = build_llm_client(config.ai)
    notifications = NotificationService(bus, state)
    moderation = ModerationPolicy(state)

    # command layer (subscribes to the bus at construction)
    registry = build_registry()
    dispatcher = CommandDispatcher(
        config,
        bus,
        registry,
        music=music,
        state=state,
        llm=llm,
        moderation=moderation,
    )

    return Container(
        config=config,
        bus=bus,
        state=state,
        device=device,
        reader=reader,
        sender=sender,
        registry=registry,
        dispatcher=dispatcher,
        queue=queue,
        player=player,
        engine=engine,
        music=music,
        notifications=notifications,
        llm=llm,
    )
