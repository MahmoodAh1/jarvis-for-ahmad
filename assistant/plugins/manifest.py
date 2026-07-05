"""Load and validate a plugin.yaml into a PluginManifest.

Also checks the plugin's ``requires_core`` against the running core version so
a plugin built for a newer core is rejected with a clear message rather than
failing mysteriously mid-run.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from pydantic import ValidationError

from assistant import __version__
from assistant.core.errors import PluginError
from assistant.models.plugin import PluginManifest

_REQUIREMENT = re.compile(r"^(>=|==|>)?\s*(\d+)\.(\d+)(?:\.(\d+))?$")


def load_manifest(path: Path) -> PluginManifest:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PluginError(f"cannot read manifest {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise PluginError(f"manifest {path} must be a mapping")
    try:
        return PluginManifest(**raw)
    except ValidationError as exc:
        raise PluginError(f"invalid manifest {path}: {exc}") from exc


def _parse_version(text: str) -> tuple[int, int, int]:
    parts = text.split(".")
    nums = [int(p) for p in parts[:3]]
    while len(nums) < 3:
        nums.append(0)
    return nums[0], nums[1], nums[2]


def core_satisfies(requirement: str) -> bool:
    """Whether the running core version satisfies ``requirement`` (e.g. '>=0.1')."""
    match = _REQUIREMENT.match(requirement.strip())
    if match is None:
        raise PluginError(f"unparseable requires_core {requirement!r}")
    operator = match.group(1) or ">="
    wanted = (int(match.group(2)), int(match.group(3)), int(match.group(4) or 0))
    current = _parse_version(__version__)
    if operator == "==":
        return current == wanted
    if operator == ">":
        return current > wanted
    return current >= wanted
