"""Token and cost accounting for every LLM call.

Records are appended to a daily JSONL file under ``data/usage/`` (durable,
greppable, and trivially migrated into SQLite when the database milestone
lands) and mirrored in memory for same-day summaries.

Pricing: the default configuration uses free tiers, so ``PRICING`` starts
empty and every unknown model costs $0. When a paid provider is configured,
add its models here — the ceiling check in the router activates automatically.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from loguru import logger

from assistant.models.messages import TokenUsage

# model name -> (USD per 1M input tokens, USD per 1M output tokens)
PRICING: dict[str, tuple[float, float]] = {}

_warned_models: set[str] = set()


def estimate_cost(model: str, usage: TokenUsage) -> float:
    pricing = PRICING.get(model)
    if pricing is None:
        if model not in _warned_models:
            _warned_models.add(model)
            logger.debug("No pricing for model {!r}; recording cost as $0", model)
        return 0.0
    input_price, output_price = pricing
    return (
        usage.input_tokens * input_price + usage.output_tokens * output_price
    ) / 1_000_000


@dataclass(frozen=True)
class UsageSummary:
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float


class UsageTracker:
    def __init__(self, data_dir: Path) -> None:
        self._dir = data_dir / "usage"
        self._dir.mkdir(parents=True, exist_ok=True)
        self._day: date = date.today()
        self._records: list[dict[str, object]] = self._load(self._day)

    def record(self, provider: str, model: str, role: str, usage: TokenUsage) -> None:
        self._roll_day()
        entry: dict[str, object] = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "provider": provider,
            "model": model,
            "role": role,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cost_usd": round(estimate_cost(model, usage), 6),
        }
        self._records.append(entry)
        try:
            with self._file(self._day).open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry) + "\n")
        except OSError as exc:
            logger.error("Could not persist usage record: {}", exc)

    def today(self) -> UsageSummary:
        self._roll_day()
        return UsageSummary(
            calls=len(self._records),
            input_tokens=sum(int(r["input_tokens"]) for r in self._records),  # type: ignore[arg-type]
            output_tokens=sum(int(r["output_tokens"]) for r in self._records),  # type: ignore[arg-type]
            cost_usd=sum(float(r["cost_usd"]) for r in self._records),  # type: ignore[arg-type]
        )

    def _roll_day(self) -> None:
        today = date.today()
        if today != self._day:
            self._day = today
            self._records = self._load(today)

    def _file(self, day: date) -> Path:
        return self._dir / f"usage-{day.isoformat()}.jsonl"

    def _load(self, day: date) -> list[dict[str, object]]:
        path = self._file(day)
        if not path.is_file():
            return []
        records: list[dict[str, object]] = []
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    records.append(json.loads(line))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not load usage history from {}: {}", path, exc)
        return records
