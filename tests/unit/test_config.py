"""Config loader: layering, validation errors, path resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from assistant.config.loader import load_settings
from assistant.core.errors import ConfigError

REPO_CONFIG = Path(__file__).resolve().parents[2] / "config"


def test_repo_defaults_are_valid() -> None:
    settings = load_settings(config_dir=REPO_CONFIG)
    assert settings.app.name == "Jarvis"
    assert settings.llm.roles.chat.provider in settings.llm.providers


def test_local_config_overrides_defaults(config_dir: Path) -> None:
    (config_dir / "config.yaml").write_text(
        "logging:\n  level: WARNING\n", encoding="utf-8"
    )
    settings = load_settings(config_dir=config_dir)
    assert settings.logging.level == "WARNING"


def test_profile_overrides_local_config(config_dir: Path) -> None:
    (config_dir / "config.yaml").write_text(
        "logging:\n  level: WARNING\n", encoding="utf-8"
    )
    (config_dir / "profiles" / "work.yaml").write_text(
        "logging:\n  level: ERROR\n", encoding="utf-8"
    )
    settings = load_settings(config_dir=config_dir, profile="work")
    assert settings.logging.level == "ERROR"
    assert settings.app.profile == "work"


def test_env_overrides_yaml(config_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_LOGGING__LEVEL", "DEBUG")
    settings = load_settings(config_dir=config_dir)
    assert settings.logging.level == "DEBUG"


def test_missing_defaults_fails(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"defaults\.yaml"):
        load_settings(config_dir=tmp_path / "config")


def test_unknown_profile_lists_available(config_dir: Path) -> None:
    (config_dir / "profiles" / "home.yaml").write_text("", encoding="utf-8")
    with pytest.raises(ConfigError, match="home"):
        load_settings(config_dir=config_dir, profile="nope")


def test_invalid_value_is_readable(config_dir: Path) -> None:
    (config_dir / "config.yaml").write_text(
        "logging:\n  level: VERBOSE\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match=r"logging\.level"):
        load_settings(config_dir=config_dir)


def test_unknown_key_rejected(config_dir: Path) -> None:
    (config_dir / "config.yaml").write_text(
        "loging:\n  level: INFO\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="loging"):
        load_settings(config_dir=config_dir)


def test_role_must_use_known_provider(config_dir: Path) -> None:
    (config_dir / "config.yaml").write_text(
        "llm:\n  roles:\n    chat:\n      provider: nope\n      model: x\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="nope"):
        load_settings(config_dir=config_dir)


def test_relative_paths_resolve_to_project_root(config_dir: Path) -> None:
    settings = load_settings(config_dir=config_dir)
    assert settings.paths.data_dir.is_absolute()
    assert settings.paths.data_dir == config_dir.parent / "data"
    assert settings.sqlite_path().name == "jarvis-default.db"
    assert settings.chroma_path() == settings.paths.data_dir / "chroma"
