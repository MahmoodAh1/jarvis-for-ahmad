"""Integration: the real composition root wires the whole system together.

Exercises ``_build_assembly`` — the same code path production uses — to prove
every subsystem's tools register and the kernel is fully wired, without
network or model downloads (construction is side-effect-light).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from assistant.config.loader import load_settings
from assistant.config.settings import AppSettings

REPO_CONFIG = Path(__file__).resolve().parents[2] / "config"


@pytest.fixture
def settings(tmp_path: Path) -> AppSettings:
    s = load_settings(config_dir=REPO_CONFIG)
    # Redirect all writable paths into a temp dir; disable voice (needs a mic).
    s.paths.data_dir = tmp_path / "data"
    s.paths.logs_dir = tmp_path / "logs"
    s.voice.enabled = False
    return s


def test_assembly_registers_full_tool_surface(settings: AppSettings) -> None:
    from assistant.__main__ import _build_assembly

    assembly = _build_assembly(settings)
    names = set(assembly.tools.names())

    # A representative tool from every subsystem must be present.
    expected = {
        "system.time",  # builtin
        "files.delete",  # automation
        "shell.powershell",  # automation/shell
        "web.weather",  # web
        "web.crypto",
        "vision.analyze_screen",  # vision
        "vision.read_pdf",
        "todo.add",  # productivity
        "reminder.set",
        "timer.start",
        "task.delegate",  # multi-agent escalation
    }
    missing = expected - names
    assert not missing, f"missing tools: {missing}"
    assert len(names) > 40


def test_assembly_wires_kernel_components(settings: AppSettings) -> None:
    from assistant.__main__ import _build_assembly

    assembly = _build_assembly(settings)
    component_names = {c.name for c in assembly.kernel._components}

    assert {"database", "memory", "productivity", "plugins"} <= component_names
    assert assembly.orchestrator is not None
    assert assembly.confirmations is not None
    assert assembly.plugin_manager is not None


def test_high_tier_tools_all_require_confirmation(settings: AppSettings) -> None:
    from assistant.__main__ import _build_assembly
    from assistant.models.tools import PermissionTier

    assembly = _build_assembly(settings)
    for spec in assembly.tools.specs():
        if spec.tier is PermissionTier.HIGH:
            assert (
                spec.requires_confirmation
            ), f"{spec.name} is HIGH without confirmation"
