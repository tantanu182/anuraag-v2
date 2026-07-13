"""Tests for the DI container and the layering/import discipline."""

from __future__ import annotations

import importlib

from app.core.config import load_config
from app.core.container import Container, build_container
from app.events.event_bus import EventBus


def test_build_container_wires_config_and_bus():
    config = load_config(None, environ={})
    container = build_container(config)

    assert isinstance(container, Container)
    assert container.config is config
    assert isinstance(container.bus, EventBus)
    # Full pipeline is wired (Milestone 4).
    assert container.device is not None
    assert container.reader is not None
    assert container.dispatcher is not None
    assert container.sender is not None
    assert container.sender.dry_run is False


def test_dry_run_flag_propagates_to_sender():
    config = load_config(None, environ={})
    container = build_container(config, dry_run=True)
    assert container.sender.dry_run is True


def test_each_build_gets_its_own_bus():
    config = load_config(None, environ={})
    a = build_container(config)
    b = build_container(config)
    assert a.bus is not b.bus  # no hidden global singleton


def _imported_modules(source_path):
    """Return the set of module names imported by a Python file (via AST)."""
    import ast

    tree = ast.parse(open(source_path, encoding="utf-8").read())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_events_layer_has_no_upward_imports():
    """The events layer must not import core/wakie/commands/music/services."""
    import app.events.command as command_mod
    import app.events.device as device_mod
    import app.events.event_bus as bus_mod
    import app.events.event_types as types_mod
    import app.events.message as message_mod

    forbidden_prefixes = ("app.core", "app.wakie", "app.commands", "app.music", "app.services")
    for mod in (bus_mod, types_mod, device_mod, message_mod, command_mod):
        for imported in _imported_modules(mod.__file__):
            assert not imported.startswith(forbidden_prefixes), (
                f"{mod.__name__} imports {imported}"
            )


def test_all_packages_import_cleanly():
    """Smoke test: importing every package raises no error / cycle."""
    for name in (
        "app",
        "app.events",
        "app.core",
        "app.wakie",
        "app.commands",
        "app.commands.handlers",
        "app.music",
        "app.services",
        "app.storage",
    ):
        importlib.import_module(name)
