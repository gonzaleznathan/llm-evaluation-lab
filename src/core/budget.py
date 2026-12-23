"""Hard limits, checked before every request."""

from __future__ import annotations

import json
from dataclasses import dataclass

from src import config
from src.schemas import Budget, Price


class BudgetExceeded(Exception):
    pass


def cost_usd(input_tokens: int | None, output_tokens: int | None, price: Price | None) -> float | None:
    """Unknown price or usage stays unknown; it is never treated as zero."""
    if price is None or input_tokens is None or output_tokens is None:
        return None
    return input_tokens / 1e6 * price.input_per_million + output_tokens / 1e6 * price.output_per_million


@dataclass
class BudgetTracker:
    """Reserves the worst case first, then replaces it with actual usage when that is known."""

    budget: Budget
    requests: int = 0
    tokens: int = 0
    cost: float = 0.0

    def reserve(self, max_in: int, max_out: int, price: Price | None) -> tuple[int, float]:
        tokens = max_in + max_out
        cost = cost_usd(max_in, max_out, price) or 0.0
        limit = self.budget.max_cost_usd
        if self.requests + 1 > self.budget.max_requests:
            raise BudgetExceeded(f"Request limit of {self.budget.max_requests:,} reached")
        if self.tokens + tokens > self.budget.max_tokens:
            raise BudgetExceeded(f"The next request could exceed the limit of {self.budget.max_tokens:,} tokens")
        if limit is not None and price is None:
            raise BudgetExceeded("A cost limit is set but this model has no price")
        if limit is not None and self.cost + cost > limit:
            raise BudgetExceeded(f"The next request could exceed the cost limit of ${limit:g}")
        self.requests += 1
        self.tokens += tokens
        self.cost += cost
        return tokens, cost

    def settle(self, reserved: tuple[int, float], tokens_in: int | None, tokens_out: int | None, price: Price | None) -> None:
        """Failed calls and unreported usage keep the full reservation."""
        if tokens_in is None or tokens_out is None:
            return
        self.tokens += tokens_in + tokens_out - reserved[0]
        self.cost += (cost_usd(tokens_in, tokens_out, price) or 0.0) - reserved[1]


def load_prices() -> dict[str, Price]:
    raw = json.loads(config.PRICING_PATH.read_text(encoding="utf-8"))
    return {model: Price.model_validate(entry) for model, entry in raw.items()}
