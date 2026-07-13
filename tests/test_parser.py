"""Tests for the pure command parser."""

from __future__ import annotations

from app.commands.parser import CommandParser


def test_parses_simple_command():
    p = CommandParser("/")
    cmd = p.parse("/ping")
    assert cmd is not None
    assert cmd.name == "ping"
    assert cmd.arg_string == ""
    assert cmd.args == ()


def test_parses_command_with_args():
    p = CommandParser("/")
    cmd = p.parse("/play never gonna give you up")
    assert cmd.name == "play"
    assert cmd.arg_string == "never gonna give you up"
    assert cmd.args == ("never", "gonna", "give", "you", "up")


def test_name_is_lowercased():
    assert CommandParser("/").parse("/PING").name == "ping"


def test_non_command_returns_none():
    p = CommandParser("/")
    assert p.parse("hello there") is None
    assert p.parse("") is None
    assert p.parse("no slash /play in middle") is None  # anchored to start


def test_leading_whitespace_tolerated():
    cmd = CommandParser("/").parse("   /skip  ")
    assert cmd is not None and cmd.name == "skip"


def test_bare_prefix_is_not_a_command():
    assert CommandParser("/").parse("/") is None
    assert CommandParser("/").parse("/123") is None  # must start with a letter


def test_custom_prefix():
    p = CommandParser("!")
    assert p.parse("!ping").name == "ping"
    assert p.parse("/ping") is None


def test_empty_prefix_rejected():
    import pytest

    with pytest.raises(ValueError):
        CommandParser("")
