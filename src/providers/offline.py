"""Deterministic offline baselines. They read only the prompt, never the expected answer.

Answers are really computed. Latency, token counts and timeouts are simulated and labeled as such.
"""

from __future__ import annotations

import hashlib
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from src.providers.base import SYSTEM_PROMPT, ModelRequest, ModelResponse, ProviderError, ProviderTimeout

MODELS = {
    "rules-full": "Follows most of the written rules, but misses corrections and cannot repair malformed JSON",
    "rules-naive": "Uses shortcuts: ignores rule priority, filters and types; has a few simulated timeouts",
}
UNKNOWN = "UNKNOWN"


def _cents(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _numeric(prompt: str, naive: bool) -> str | None:
    if m := re.search(r"sold (\d+) \w+ at \$(\d+) each", prompt):
        return str(int(m[1]) * int(m[2]))
    if m := re.search(r"units for region (\w+)\?", prompt):
        rows = re.findall(r"^(\w+)\s*\|\s*(\d+)$", prompt, re.MULTILINE)
        # The naive variant misses rows whose capitalization differs.
        return str(sum(int(u) for r, u in rows if r == m[1] or (not naive and r.lower() == m[1].lower())))
    if m := re.search(r"costs \$(\d+)\. Apply a (\d+)% discount, then add (\d+)% tax", prompt):
        price, off, tax = map(Decimal, m.groups())
        if naive:  # nets the two percentages instead of applying them in sequence
            return _cents(price * (100 - off + tax) / 100)
        return _cents(price * (100 - off) / 100 * (100 + tax) / 100)
    if m := re.search(r"Sensor readings: (.+?)\. Leave out", prompt):
        parts = m[1].split(", ")
        values = [Decimal(p) for p in parts if p != "n/a"]
        return _cents(sum(values) / (len(parts) if naive else len(values)))  # naive counts n/a as zero
    return None


def _classify(prompt: str, naive: bool) -> str | None:
    if "\nTicket: " not in prompt:
        return None
    rules = re.findall(r'^\d+\. (\w+) if the text contains the word "(\w+)" or "(\w+)"$', prompt, re.MULTILINE)
    ticket = prompt.split("\nTicket: ", 1)[1]
    words = re.findall(r"\w+", ticket if naive else ticket.lower())
    hits = [(words.index(k), label) for label, *keys in rules for k in keys if k in words]
    if not hits:
        return "OTHER"
    if naive:  # first keyword in the ticket, not first rule in the list
        return min(hits)[1]
    return hits[0][1]


def _extract(prompt: str, naive: bool) -> str | None:
    if "\nOrder:\n" not in prompt:
        return None
    text = prompt.split("\nOrder:\n", 1)[1]
    if m := re.fullmatch(r"customer: (.+)\nitem: (.+)\nquantity: (\d+)\ncity: (.+)", text):
        who, item, qty, city = m.groups()
    elif m := re.match(r"(\w+ \w+)(?: from (\w+))? ordered (\d+) (\w+)\.", text):
        who, city, qty, item = m.groups()
    else:
        return text  # malformed input is returned unrepaired
    order: dict[str, Any] = {"customer": who, "item": item, "quantity": int(qty), "city": city}
    if naive and city is None:
        order["city"] = "unknown"
    if naive and int(qty) % 4 == 0:
        order["quantity"] = qty  # text instead of a number
    return json.dumps(order)


class OfflineAdapter:
    simulated = True
    needs_warmup = False

    def describe(self, model: str) -> dict[str, Any]:
        if model not in MODELS:
            raise ProviderError(f"Unknown offline baseline '{model}'")
        return {"provider": "offline", "kind": "simulated rule-based baseline", "description": MODELS[model]}

    def generate(self, model: str, request: ModelRequest) -> ModelResponse:
        self.describe(model)
        naive = model == "rules-naive"
        digest = hashlib.sha256(f"{model}\n{request.prompt}".encode("utf-8", "replace")).digest()
        if naive and digest[0] < 13:  # about 5% of prompts, always the same ones
            raise ProviderTimeout("Simulated timeout (offline demo)")
        answer = None
        for solver in (_numeric, _classify, _extract):
            if (answer := solver(request.prompt, naive)) is not None:
                break
        text = UNKNOWN if answer is None else answer
        base = 40 if naive else 180
        return ModelResponse(
            text=text,
            latency_ms=float(base + digest[1] * (0.2 if naive else 0.8)),
            input_tokens=max(1, (len(SYSTEM_PROMPT) + len(request.prompt)) // 4),
            output_tokens=max(1, len(text) // 4),
            finish_reason="simulated",
            simulated=True,
        )

    def release(self, model: str) -> None:
        return None
