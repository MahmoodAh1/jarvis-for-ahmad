"""Layered configuration loading.

Precedence (lowest -> highest):
``config/defaults.yaml`` -> ``config/config.yaml`` -> ``config/profiles/<profile>.yaml``
-> environment variables (``JARVIS_*``, with ``__`` as the nesting delimiter).

``.env`` at the project root is loaded into the process environment first, so
it feeds both config overrides and API keys.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import ValidationError

from assistant.config.settings import AppSettings
from assistant.core.errors import ConfigError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_DIR = PROJECT_ROOT / "config"
PROFILE_ENV_VAR = "JARVIS_APP__PROFILE"


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc
    if raw is None:  # file with only comments
        return {}
    if not isinstance(raw, dict):
        raise ConfigError(
            f"{path} must contain a mapping at the top level, got {type(raw).__name__}"
        )
    return raw


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge mappings; scalars and lists in ``override`` replace."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def available_profiles(config_dir: Path = DEFAULT_CONFIG_DIR) -> list[str]:
    profiles_dir = config_dir / "profiles"
    if not profiles_dir.is_dir():
        return []
    return sorted(p.stem for p in profiles_dir.glob("*.yaml"))


def _format_validation_error(exc: ValidationError) -> str:
    lines = ["Configuration is invalid:"]
    for err in exc.errors():
        loc = ".".join(str(part) for part in err["loc"])
        lines.append(f"  - {loc}: {err['msg']}")
    return "\n".join(lines)


def load_settings(
    config_dir: Path | None = None, profile: str | None = None
) -> AppSettings:
    """Load, layer, validate, and path-resolve application settings."""
    resolved_dir = (config_dir or DEFAULT_CONFIG_DIR).resolve()
    project_root = resolved_dir.parent

    load_dotenv(project_root / ".env", override=False)

    defaults_path = resolved_dir / "defaults.yaml"
    if not defaults_path.is_file():
        raise ConfigError(f"Missing required config file: {defaults_path}")
    merged = _read_yaml(defaults_path)

    local_path = resolved_dir / "config.yaml"
    if local_path.is_file():
        merged = _deep_merge(merged, _read_yaml(local_path))

    explicit = profile or os.environ.get(PROFILE_ENV_VAR)
    app_section = merged.get("app") or {}
    resolved_profile = explicit or str(app_section.get("profile", "default"))
    profile_path = resolved_dir / "profiles" / f"{resolved_profile}.yaml"
    if profile_path.is_file():
        merged = _deep_merge(merged, _read_yaml(profile_path))
    elif explicit:
        known = ", ".join(available_profiles(resolved_dir)) or "none"
        raise ConfigError(
            f"Profile {resolved_profile!r} not found (available: {known})"
        )
    merged = _deep_merge(merged, {"app": {"profile": resolved_profile}})

    try:
        settings = AppSettings(**merged)
    except ValidationError as exc:
        raise ConfigError(_format_validation_error(exc)) from exc

    _resolve_paths(settings, project_root)
    return settings


def _resolve_paths(settings: AppSettings, root: Path) -> None:
    paths = settings.paths
    if not paths.data_dir.is_absolute():
        paths.data_dir = root / paths.data_dir
    if not paths.logs_dir.is_absolute():
        paths.logs_dir = root / paths.logs_dir
    if not paths.plugins_dir.is_absolute():
        paths.plugins_dir = root / paths.plugins_dir
