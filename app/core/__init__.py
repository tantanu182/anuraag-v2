"""Core cross-cutting foundation: config, logging, DI container, lifecycle.

Depends only on the ``events`` layer (and the standard library). Feature
packages (``wakie``, ``commands``, ``music``, ``services``) may depend on
``core`` and ``events``, never the other way around.

Only the *leaf* foundation modules (``config``, ``logging_setup``) are re-exported
here. ``container`` and ``lifecycle`` are the composition root: they import every
feature module, so importing them from this package ``__init__`` would create a
cycle (a feature module importing ``app.core.config`` would pull in the whole
graph). Import those directly from their submodules instead:
``from app.core.container import build_container``.
"""

from app.core.config import AppConfig, ConfigError, load_config
from app.core.logging_setup import get_logger, setup_logging

__all__ = [
    "AppConfig",
    "ConfigError",
    "load_config",
    "get_logger",
    "setup_logging",
]
