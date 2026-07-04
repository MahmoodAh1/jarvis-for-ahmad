"""Built-in tools that ship with the core (all SAFE tier)."""

from __future__ import annotations

from datetime import datetime

from assistant.llm.usage import UsageTracker
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry


def register_builtin_tools(registry: ToolRegistry, usage: UsageTracker) -> None:
    async def current_time() -> str:
        return datetime.now().strftime("%A, %B %d %Y, %I:%M:%S %p")

    registry.register(
        ToolSpec(
            name="system.time",
            description="Get the current local date and time.",
        ),
        current_time,
    )

    async def usage_today() -> str:
        summary = usage.today()
        return (
            f"Today: {summary.calls} LLM calls, {summary.input_tokens} input tokens, "
            f"{summary.output_tokens} output tokens, ${summary.cost_usd:.4f} estimated cost."
        )

    registry.register(
        ToolSpec(
            name="system.usage",
            description="Report today's LLM API usage (calls, tokens, estimated cost).",
        ),
        usage_today,
    )
