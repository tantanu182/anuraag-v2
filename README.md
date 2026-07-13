# Wakie Music Bot V2

An event-driven, modular rebuild of the Wakie Music Bot. Everything communicates
through a central **Event Bus** — no feature module calls another directly — which
is what keeps the system decoupled, testable, and free of the race conditions and
tangled coupling that destabilised V1.

> **Status: Milestones 1–10 implemented.** Foundation, device session, reliable
> reader, command pipeline, music (queue / player / YouTube / autoplay),
> moderation, and the AI extension layer. 139 tests, device-free.

## Architecture

```
app/
  events/     pure event vocabulary + the Event Bus   (depends on nothing)
  core/       config, logging, DI, lifecycle, state, permissions
  wakie/      device session, reader, sender          (M2-M4)  ┐ feature modules:
  commands/   parser/registry/dispatch/handlers        (M4)    │ depend on core +
  music/      queue/player/youtube/autoplay/engine   (M5-M8)   │ events; talk to
  services/   moderation, notifications, ai           (M9-10)  ┘ each other ONLY
  storage/    persistence adapters                              via the bus
```

**Dependency rule (enforced by tests):** dependencies point downward only.
`events` imports nothing app-specific; feature modules never import one another
(they meet at the bus, and shared concepts like `PermissionTier` live in `core`).

## Pipeline

```
reader ─MessageReceived▶ dispatcher ─▶ handler ─▶ SendMessageRequested ─▶ sender ─▶ chat
                                          └▶ MusicController ─▶ queue ◀─ PlaybackEngine ─▶ player
                                                                              └▶ PlaybackStarted ─▶ notifications
```

## Commands

- **Public:** `/add` (aka `/play`,`/a`) `/dedicate` `/queue` (`/q`) `/upnext` `/np` `/remove` `/skip` (`/s`) `/clear` `/volume` `/status` `/greet` `/help` `/show-admins` `/whoami` `/ping` `/echo` · `/talk` (aka `/ask`, if AI configured)
- **Delegated (mods):** `/pause` `/resume` `/stop` `/vol`
- **Owner:** `/move` `/lock` `/unlock` `/mute` `/unmute` `/block` `/unblock` `/clearcache` `/say`

Ownership rules: a regular user can only `/skip`/`/remove`/`/clear` songs **they**
added; mods and the owner can act on any. Each user may have up to
`music.max_per_user` (default 3) songs queued at once; the whole queue is capped
at `music.max_queue_size` (default 15). Reply wording matches V1.

## Requirements

- Python **3.13** (use the `py` launcher — `python` is not on PATH here)
- LDPlayer + ADB (reader/sender), VLC + a VB-Audio virtual cable (playback),
  optional LLM API key (`/talk`)

## Setup

```sh
py -m pip install -r requirements.txt
```

## Run

```sh
py -m app                 # LIVE: reads and replies in the room (uses config/config.yaml)
py -m app --dry-run       # reads + processes, but LOGS replies instead of sending
py -m app --config path/to/config.yaml
```

`--dry-run` is the safe way to watch the whole pipeline against a real room
without posting anything. `Ctrl+C` shuts down gracefully.

## Configuration

Precedence: dataclass defaults < `config/config.yaml` < environment variables.
Env overrides use the `WAKIE_` prefix with `__` for nesting, e.g.
`WAKIE_DEVICE__SERIAL=127.0.0.1:5555`, `WAKIE_AI__API_KEY=sk-ant-...`. See
`config/config.example.yaml` and `.env.example`.

## Test

```sh
py -m pytest                       # 139 device-free unit tests
py scripts/diag_event_bus.py       # bus delivery + error isolation
py scripts/diag_device.py          # connect to LDPlayer, print diagnostics
py scripts/diag_reader.py          # live: read chat, show dedup
py scripts/diag_reader.py <x.xml>  # offline: parse a captured dump
```
