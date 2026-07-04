"""The security gate every tool call passes through.

Tier rules: SAFE and LOW run freely; MEDIUM asks unless disabled in config;
HIGH always asks (the ToolSpec model already rejects HIGH tools that don't
declare confirmation). Every decision and outcome is audited.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

from assistant.config.settings import SecuritySettings
from assistant.models.messages import ToolCall, ToolResult
from assistant.models.tools import PermissionTier, ToolSpec
from assistant.security.audit import AuditLog
from assistant.security.confirmations import ConfirmationService
from assistant.security.policy import SecurityPolicy


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str = ""


class SecurityService:
    def __init__(
        self,
        settings: SecuritySettings,
        confirmations: ConfirmationService,
        audit: AuditLog,
    ) -> None:
        self._settings = settings
        self._confirmations = confirmations
        self._audit = audit
        self.policy = SecurityPolicy(settings)

    async def authorize_tool(
        self, spec: ToolSpec, call: ToolCall, correlation_id: UUID | None
    ) -> Verdict:
        needs_confirmation = spec.requires_confirmation or (
            spec.tier is PermissionTier.MEDIUM and self._settings.confirm_medium_tier
        )
        if not needs_confirmation:
            await self._audit.record(
                "tool.authorize",
                call.name,
                decision="allowed",
                params=call.arguments,
                detail=f"tier {spec.tier.name}",
                correlation_id=correlation_id,
            )
            return Verdict(allowed=True)

        description = (
            f"Jarvis wants to run [{spec.tier.name}] {call.name} "
            f"with {json.dumps(call.arguments)[:200]}"
        )
        approved = await self._confirmations.confirm(description, correlation_id)
        await self._audit.record(
            "tool.authorize",
            call.name,
            decision="approved" if approved else "denied",
            params=call.arguments,
            detail=f"tier {spec.tier.name}, user confirmation",
            correlation_id=correlation_id,
        )
        if approved:
            return Verdict(allowed=True)
        return Verdict(
            allowed=False, reason="the user declined the confirmation prompt"
        )

    async def audit_tool_result(
        self, call: ToolCall, result: ToolResult, correlation_id: UUID | None
    ) -> None:
        await self._audit.record(
            "tool.result",
            call.name,
            decision="error" if result.is_error else "ok",
            detail=result.content[:300],
            correlation_id=correlation_id,
        )
