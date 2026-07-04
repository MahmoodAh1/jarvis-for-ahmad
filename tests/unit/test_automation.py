"""Automation tools: registration/tiers, file-op safety, shell blocklist.

OS-mutating tools (input, power, window focus) are exercised only for their
registration and tier metadata; their side effects are covered by live
verification, not the unit suite.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from assistant.automation import register_automation_tools
from assistant.automation.files import register_file_tools
from assistant.automation.shell import register_shell_tools
from assistant.config.settings import AutomationSettings, SecuritySettings
from assistant.models.messages import ToolCall
from assistant.models.tools import PermissionTier
from assistant.security.policy import SecurityPolicy
from assistant.tools.registry import ToolRegistry


def _policy() -> SecurityPolicy:
    return SecurityPolicy(
        SecuritySettings(
            protected_paths=[Path("C:/Windows")],
            blocked_commands=["format", "rmdir /s"],
        )
    )


async def _run(registry: ToolRegistry, name: str, **arguments: object) -> str:
    result = await registry.execute(
        ToolCall(id="c", name=name, arguments=arguments), timeout_s=15
    )
    return result.content


# --- registration & tiers -----------------------------------------------------


def test_registers_expected_tools_with_correct_tiers() -> None:
    registry = ToolRegistry()
    register_automation_tools(registry, _policy(), AutomationSettings())
    by_name = {spec.name: spec for spec in registry.specs()}

    # A representative tool from each capability area exists.
    for name in (
        "files.search",
        "files.delete",
        "apps.open",
        "windows.list",
        "input.type_text",
        "clipboard.get",
        "media.set_volume",
        "power.shutdown",
        "shell.powershell",
        "processes.list",
        "notifications.show",
    ):
        assert name in by_name, f"missing tool {name}"

    assert by_name["files.search"].tier is PermissionTier.SAFE
    assert by_name["files.move"].tier is PermissionTier.MEDIUM
    assert by_name["files.delete"].tier is PermissionTier.HIGH
    assert by_name["power.shutdown"].tier is PermissionTier.HIGH
    assert by_name["shell.powershell"].tier is PermissionTier.HIGH


def test_every_high_tier_tool_requires_confirmation() -> None:
    registry = ToolRegistry()
    register_automation_tools(registry, _policy(), AutomationSettings())
    for spec in registry.specs():
        if spec.tier is PermissionTier.HIGH:
            assert (
                spec.requires_confirmation
            ), f"{spec.name} is HIGH but skips confirmation"


def test_disabled_automation_registers_nothing() -> None:
    registry = ToolRegistry()
    register_automation_tools(registry, _policy(), AutomationSettings(enabled=False))
    assert registry.names() == []


def test_shell_can_be_disabled_independently() -> None:
    registry = ToolRegistry()
    register_shell_tools(registry, _policy(), AutomationSettings(shell_enabled=False))
    assert registry.names() == []


# --- file operation safety ----------------------------------------------------


async def test_file_ops_roundtrip(tmp_path: Path) -> None:
    registry = ToolRegistry()
    register_file_tools(registry, _policy())
    src = tmp_path / "note.txt"
    src.write_text("hello", encoding="utf-8")

    folder_msg = await _run(registry, "files.create_folder", path=str(tmp_path / "sub"))
    assert "Created folder" in folder_msg

    copied = tmp_path / "sub" / "note-copy.txt"
    assert "Copied" in await _run(
        registry, "files.copy", source=str(src), destination=str(copied)
    )
    assert copied.read_text(encoding="utf-8") == "hello"

    renamed = tmp_path / "sub" / "renamed.txt"
    assert "Renamed" in await _run(
        registry, "files.rename", source=str(copied), destination=str(renamed)
    )
    assert renamed.exists() and not copied.exists()

    found = await _run(
        registry, "files.search", query="renamed", directory=str(tmp_path)
    )
    assert "renamed.txt" in found


async def test_move_into_protected_path_refused(tmp_path: Path) -> None:
    registry = ToolRegistry()
    register_file_tools(registry, _policy())
    src = tmp_path / "f.txt"
    src.write_text("x", encoding="utf-8")
    msg = await _run(
        registry, "files.move", source=str(src), destination="C:/Windows/f.txt"
    )
    assert "protected" in msg.lower()
    assert src.exists()  # untouched


async def test_delete_refuses_missing_and_protected(tmp_path: Path) -> None:
    registry = ToolRegistry()
    register_file_tools(registry, _policy())
    assert "Does not exist" in await _run(
        registry, "files.delete", path=str(tmp_path / "ghost.txt")
    )
    assert (
        "protected"
        in (await _run(registry, "files.delete", path="C:/Windows/System32")).lower()
    )


async def test_copy_refuses_existing_destination(tmp_path: Path) -> None:
    registry = ToolRegistry()
    register_file_tools(registry, _policy())
    src, dst = tmp_path / "a.txt", tmp_path / "b.txt"
    src.write_text("1", encoding="utf-8")
    dst.write_text("2", encoding="utf-8")
    msg = await _run(registry, "files.copy", source=str(src), destination=str(dst))
    assert "already exists" in msg
    assert dst.read_text(encoding="utf-8") == "2"  # not overwritten


# --- shell blocklist ----------------------------------------------------------


async def test_shell_refuses_blocked_command() -> None:
    registry = ToolRegistry()
    register_shell_tools(registry, _policy(), AutomationSettings())
    msg = await _run(registry, "shell.powershell", command="format C: /q")
    assert "blocked pattern" in msg
    assert "format" in msg


@pytest.mark.skipif(
    __import__("sys").platform != "win32", reason="PowerShell only on Windows"
)
async def test_shell_runs_allowed_command() -> None:
    registry = ToolRegistry()
    register_shell_tools(registry, _policy(), AutomationSettings())
    msg = await _run(registry, "shell.powershell", command="Write-Output 'jarvis-ok'")
    assert "jarvis-ok" in msg
    assert "exit 0" in msg
