"""Security layer: vault, policy, confirmations, the tool gate, audit."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest

from assistant.brain.tool_executor import ToolExecutor
from assistant.config.settings import SecuritySettings
from assistant.core.events.bus import EventBus
from assistant.database.engine import Database
from assistant.models.events import Event
from assistant.models.messages import ToolCall
from assistant.models.tools import PermissionTier, ToolSpec
from assistant.security.audit import AuditLog
from assistant.security.confirmations import ConfirmationService
from assistant.security.policy import SecurityPolicy
from assistant.security.service import SecurityService
from assistant.security.vault import SecretVault
from assistant.tools.registry import ToolRegistry

# --- vault -------------------------------------------------------------------


class FakeKeyring:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, name: str) -> str | None:
        return self.store.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        self.store[(service, name)] = value

    def delete_password(self, service: str, name: str) -> None:
        self.store.pop((service, name), None)


def test_vault_prefers_keyring_then_env(monkeypatch: pytest.MonkeyPatch) -> None:
    vault = SecretVault()
    vault._keyring = FakeKeyring()
    monkeypatch.setenv("MY_TEST_KEY", "from-env")
    assert vault.get("MY_TEST_KEY") == "from-env"
    assert vault.source("MY_TEST_KEY") == "env"
    vault.set("MY_TEST_KEY", "from-vault")
    assert vault.get("MY_TEST_KEY") == "from-vault"
    assert vault.source("MY_TEST_KEY") == "vault"
    vault.delete("MY_TEST_KEY")
    assert vault.get("MY_TEST_KEY") == "from-env"


def test_vault_missing_secret_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    vault = SecretVault()
    vault._keyring = FakeKeyring()
    monkeypatch.delenv("NOPE_KEY", raising=False)
    assert vault.get("NOPE_KEY") is None
    assert vault.source("NOPE_KEY") is None


# --- policy ------------------------------------------------------------------


def _policy() -> SecurityPolicy:
    return SecurityPolicy(
        SecuritySettings(
            protected_paths=[Path("C:/Windows"), Path("C:/Program Files")],
            blocked_commands=["format", "vssadmin delete"],
            allowed_apps=["spotify"],
        )
    )


def test_command_blocklist_matches_case_insensitively() -> None:
    policy = _policy()
    assert policy.command_blocked("FORMAT D: /q") == "format"
    assert policy.command_blocked("VSSADMIN Delete Shadows") == "vssadmin delete"
    assert policy.command_blocked("echo hello") is None


def test_protected_paths_cover_subtrees_case_insensitively() -> None:
    policy = _policy()
    assert policy.path_protected(Path("C:/Windows/System32/kernel32.dll")) is not None
    assert policy.path_protected(Path("c:/windows")) is not None
    assert (
        policy.path_protected(Path("C:/Windows-backup/x.txt")) is None
    )  # sibling, not child
    assert policy.path_protected(Path("D:/projs/jarvis/README.md")) is None


def test_app_allowlist() -> None:
    policy = _policy()
    assert policy.app_allowed("Spotify") is True
    assert policy.app_allowed("regedit") is False


# --- service + confirmations + audit ------------------------------------------


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    bus = EventBus()
    yield bus
    await bus.stop()


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "security.db")
    await database.init()
    yield database
    await database.dispose()


class PromptRecorder:
    def __init__(self, answer: bool | None = True, delay_s: float = 0.0) -> None:
        self.answer = answer
        self.delay_s = delay_s
        self.asked: list[str] = []

    async def __call__(self, description: str) -> bool:
        self.asked.append(description)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        return bool(self.answer)


def _service(
    db: Database,
    bus: EventBus,
    prompt: PromptRecorder | None,
    *,
    confirm_medium: bool = True,
    timeout_s: float = 1.0,
) -> SecurityService:
    confirmations = ConfirmationService(bus, timeout_s=timeout_s)
    if prompt is not None:
        confirmations.register_prompt(prompt)
    return SecurityService(
        SecuritySettings(confirm_medium_tier=confirm_medium),
        confirmations,
        AuditLog(db),
    )


def _spec(tier: PermissionTier) -> ToolSpec:
    return ToolSpec(
        name="testing.act",
        description="test action",
        tier=tier,
        requires_confirmation=tier is PermissionTier.HIGH,
    )


def _call() -> ToolCall:
    return ToolCall(id="c1", name="testing.act", arguments={"x": 1})


async def test_safe_and_low_pass_without_prompt(db: Database, bus: EventBus) -> None:
    prompt = PromptRecorder()
    service = _service(db, bus, prompt)
    for tier in (PermissionTier.SAFE, PermissionTier.LOW):
        verdict = await service.authorize_tool(_spec(tier), _call(), uuid4())
        assert verdict.allowed
    assert prompt.asked == []


async def test_medium_prompts_and_respects_answer(db: Database, bus: EventBus) -> None:
    approve = PromptRecorder(answer=True)
    service = _service(db, bus, approve)
    assert (
        await service.authorize_tool(_spec(PermissionTier.MEDIUM), _call(), uuid4())
    ).allowed
    assert len(approve.asked) == 1
    assert "testing.act" in approve.asked[0]

    deny = PromptRecorder(answer=False)
    service = _service(db, bus, deny)
    verdict = await service.authorize_tool(
        _spec(PermissionTier.MEDIUM), _call(), uuid4()
    )
    assert not verdict.allowed
    assert "declined" in verdict.reason


async def test_medium_skips_prompt_when_disabled(db: Database, bus: EventBus) -> None:
    prompt = PromptRecorder()
    service = _service(db, bus, prompt, confirm_medium=False)
    verdict = await service.authorize_tool(
        _spec(PermissionTier.MEDIUM), _call(), uuid4()
    )
    assert verdict.allowed
    assert prompt.asked == []


async def test_high_always_prompts_even_with_medium_disabled(
    db: Database, bus: EventBus
) -> None:
    prompt = PromptRecorder(answer=True)
    service = _service(db, bus, prompt, confirm_medium=False)
    verdict = await service.authorize_tool(_spec(PermissionTier.HIGH), _call(), uuid4())
    assert verdict.allowed
    assert len(prompt.asked) == 1


async def test_no_prompt_surface_denies(db: Database, bus: EventBus) -> None:
    service = _service(db, bus, prompt=None)
    verdict = await service.authorize_tool(_spec(PermissionTier.HIGH), _call(), uuid4())
    assert not verdict.allowed


async def test_prompt_timeout_denies(db: Database, bus: EventBus) -> None:
    slow = PromptRecorder(answer=True, delay_s=60)
    service = _service(db, bus, slow, timeout_s=0.05)
    verdict = await service.authorize_tool(_spec(PermissionTier.HIGH), _call(), uuid4())
    assert not verdict.allowed


async def test_decisions_are_audited(db: Database, bus: EventBus) -> None:
    service = _service(db, bus, PromptRecorder(answer=False))
    await service.authorize_tool(_spec(PermissionTier.HIGH), _call(), uuid4())
    entries = await AuditLog(db).recent()
    assert entries[0].category == "tool.authorize"
    assert entries[0].action == "testing.act"
    assert entries[0].decision == "denied"


async def test_audit_scrubs_secret_params(db: Database) -> None:
    audit = AuditLog(db)
    await audit.record(
        "tool.authorize",
        "web.request",
        decision="allowed",
        params={"api_key": "sk-abcdef1234567890"},
    )
    entry = (await audit.recent())[0]
    assert entry.params is not None
    assert "sk-abcdef1234567890" not in entry.params
    assert "REDACTED" in entry.params


async def test_confirmation_publishes_bus_events(db: Database, bus: EventBus) -> None:
    topics: list[str] = []

    async def listen(event: Event) -> None:
        topics.append(event.topic)

    bus.subscribe("security.*", listen)
    service = _service(db, bus, PromptRecorder(answer=True))
    await service.authorize_tool(_spec(PermissionTier.HIGH), _call(), uuid4())
    for _ in range(20):
        await asyncio.sleep(0)
    assert "security.confirmation.required" in topics
    assert "security.confirmation.resolved" in topics


# --- the executor gate ---------------------------------------------------------


async def test_executor_blocks_denied_tool(db: Database, bus: EventBus) -> None:
    executed: list[int] = []
    registry = ToolRegistry()

    async def dangerous() -> str:
        executed.append(1)
        return "done"

    registry.register(
        ToolSpec(
            name="testing.danger",
            description="dangerous action",
            tier=PermissionTier.HIGH,
            requires_confirmation=True,
        ),
        dangerous,
    )
    service = _service(db, bus, PromptRecorder(answer=False))
    executor = ToolExecutor(registry, bus, timeout_s=5, security=service)
    result = await executor.run(
        ToolCall(id="c1", name="testing.danger", arguments={}), uuid4()
    )
    assert result.is_error
    assert "Not executed" in result.content
    assert executed == []  # the handler never ran


async def test_executor_runs_approved_tool_and_audits(
    db: Database, bus: EventBus
) -> None:
    registry = ToolRegistry()

    async def dangerous() -> str:
        return "done"

    registry.register(
        ToolSpec(
            name="testing.danger",
            description="dangerous action",
            tier=PermissionTier.HIGH,
            requires_confirmation=True,
        ),
        dangerous,
    )
    service = _service(db, bus, PromptRecorder(answer=True))
    executor = ToolExecutor(registry, bus, timeout_s=5, security=service)
    result = await executor.run(
        ToolCall(id="c1", name="testing.danger", arguments={}), uuid4()
    )
    assert result.is_error is False
    assert result.content == "done"
    entries = await AuditLog(db).recent()
    categories = {e.category for e in entries}
    assert {"tool.authorize", "tool.result"} <= categories
