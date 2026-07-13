"""Tests for layered configuration loading and validation."""

from __future__ import annotations

import textwrap

import pytest

from app.core.config import AppConfig, ConfigError, load_config


def _write(tmp_path, text: str):
    path = tmp_path / "config.yaml"
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


def test_defaults_when_no_file():
    config = load_config(None, environ={})
    assert isinstance(config, AppConfig)
    assert config.device.serial == "emulator-5554"
    assert config.device.package == "com.wakie.android"
    assert config.polling.interval == 1.0
    assert config.logging.level == "INFO"


def test_yaml_values_load(tmp_path):
    path = _write(
        tmp_path,
        """
        device:
          serial: 127.0.0.1:5555
        polling:
          interval: 2.5
        identity:
          delegated_users:
            - alice
            - bob
        """,
    )
    config = load_config(path, environ={})
    assert config.device.serial == "127.0.0.1:5555"
    assert config.polling.interval == 2.5
    assert config.identity.delegated_users == ("alice", "bob")


def test_env_override_wins_over_yaml(tmp_path):
    path = _write(
        tmp_path,
        """
        device:
          serial: from-yaml
        """,
    )
    config = load_config(
        path, environ={"WAKIE_DEVICE__SERIAL": "from-env"}
    )
    assert config.device.serial == "from-env"


def test_env_override_type_coercion():
    config = load_config(
        None,
        environ={
            "WAKIE_POLLING__INTERVAL": "3.0",
            "WAKIE_DEVICE__CONNECT_TIMEOUT": "45",
            "WAKIE_LOGGING__TO_FILE": "false",
            "WAKIE_IDENTITY__DELEGATED_USERS": "a, b ,c",
        },
    )
    assert config.polling.interval == 3.0
    assert config.device.connect_timeout == 45
    assert config.logging.to_file is False
    assert config.identity.delegated_users == ("a", "b", "c")


def test_bad_type_raises_config_error():
    with pytest.raises(ConfigError):
        load_config(None, environ={"WAKIE_POLLING__INTERVAL": "not-a-number"})


def test_bad_bool_raises_config_error():
    with pytest.raises(ConfigError):
        load_config(None, environ={"WAKIE_LOGGING__TO_FILE": "maybe"})


def test_unknown_key_raises_config_error(tmp_path):
    path = _write(
        tmp_path,
        """
        device:
          bogus_key: 1
        """,
    )
    with pytest.raises(ConfigError):
        load_config(path, environ={})


def test_non_mapping_top_level_raises(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path, environ={})
