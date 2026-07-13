"""Wakie Music Bot V2 — event-driven, modular application package.

Layering (dependencies point downward only):

    events/     pure event vocabulary + the Event Bus (depends on nothing)
      ^
    core/       config, logging, DI container, lifecycle (depends on events)
      ^
    wakie/  commands/  music/  services/   feature modules
            (depend on core + events; NEVER on each other — they
             communicate exclusively through the Event Bus)

See the milestone plan for how the tree grows.
"""

__version__ = "2.0.0-m1"
