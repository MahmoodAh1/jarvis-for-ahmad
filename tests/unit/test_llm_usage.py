"""Usage tracker: recording, summaries, JSONL persistence."""

from __future__ import annotations

from pathlib import Path

from assistant.llm.usage import PRICING, UsageTracker, estimate_cost
from assistant.models.messages import TokenUsage


def test_record_and_summarize(tmp_path: Path) -> None:
    tracker = UsageTracker(tmp_path)
    tracker.record(
        "groq", "llama-3.3-70b-versatile", "chat", TokenUsage(input_tokens=100, output_tokens=50)
    )
    tracker.record(
        "gemini", "gemini-2.5-flash", "vision", TokenUsage(input_tokens=200, output_tokens=20)
    )

    summary = tracker.today()
    assert summary.calls == 2
    assert summary.input_tokens == 300
    assert summary.output_tokens == 70
    assert summary.cost_usd == 0.0  # free-tier models carry no pricing


def test_persists_across_instances(tmp_path: Path) -> None:
    UsageTracker(tmp_path).record("groq", "m", "chat", TokenUsage(input_tokens=10, output_tokens=5))
    reloaded = UsageTracker(tmp_path)
    assert reloaded.today().calls == 1
    assert reloaded.today().input_tokens == 10


def test_estimate_cost_uses_pricing_table() -> None:
    PRICING["test-paid-model"] = (1.0, 2.0)  # $1/M in, $2/M out
    try:
        cost = estimate_cost(
            "test-paid-model", TokenUsage(input_tokens=1_000_000, output_tokens=500_000)
        )
        assert cost == 2.0
    finally:
        del PRICING["test-paid-model"]


def test_unknown_model_costs_zero(tmp_path: Path) -> None:
    assert (
        estimate_cost("mystery-model", TokenUsage(input_tokens=1_000_000, output_tokens=1_000_000))
        == 0.0
    )
