"""Synthetic suite. Every expected answer is computed from the source record, never by a model."""

from __future__ import annotations

import json
import random
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from src.schemas import Case

ITEMS = ["notebooks", "lamps", "kettles", "backpacks", "chairs", "monitors", "mugs", "cables"]
REGIONS = ["North", "South", "East", "West"]
NAMES = ["Avery Stone", "Jordan Lee", "Morgan Diaz", "Riley Chen", "Casey Patel", "Quinn Harper"]
CITIES = ["Austin", "Denver", "Boston", "Seattle", "Tampa", "Chicago"]
NUMBER_ONLY = "Reply with only the number."

TICKET_RULES = """Classify the support ticket. Check the rules in order and use the first one that applies. Ignore letter case.
1. BILLING if the text contains the word "refund" or "invoice"
2. ACCESS if the text contains the word "password" or "login"
3. SHIPPING if the text contains the word "package" or "delivery"
4. OTHER if none of the above apply
Reply with only the label."""

ORDER_SCHEMA = {
    "type": "object",
    "properties": {
        "customer": {"type": "string"},
        "item": {"type": "string"},
        "quantity": {"type": "integer"},
        "city": {"type": ["string", "null"]},
    },
    "required": ["customer", "item", "quantity", "city"],
    "additionalProperties": False,
}
ORDER_PROMPT = """Extract the order as one JSON object with exactly these keys: customer (text), item (text), \
quantity (whole number), city (text, or null if not stated). If the text contains a correction, use the corrected \
value. Reply with only the JSON.

Order:
"""


def _money(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _case(cid: str, category: str, level: str, text: str, expected: Any, kind: str, cfg: dict, *tags: str) -> Case:
    return Case(case_id=cid, category=category, difficulty=level, input=text, expected=expected,
                evaluator_type=kind, evaluator_config=cfg, tags=list(tags))


def _numeric(rng: random.Random) -> list[Case]:
    cases = []

    def add(level: str, text: str, expected: float, *tags: str) -> None:
        cfg = {"atol": 0.0101}  # absorbs a rounding-mode difference of one cent
        cid = f"num-{len(cases) + 1:03d}"
        cases.append(_case(cid, "numeric_qa", level, f"{text} {NUMBER_ONLY}", expected, "numeric_tolerance", cfg, *tags))

    for i in range(8):
        units, price = rng.randint(12, 89), rng.randint(3, 48)
        add("easy", f"A shop sold {units} {ITEMS[i]} at ${price} each. What was the total in dollars?",
            units * price, "multiplication")
    for i in range(8):
        regions = REGIONS + rng.sample(REGIONS, 2)
        rng.shuffle(regions)
        rows = [(r, rng.randint(15, 180)) for r in regions]
        target = REGIONS[i % 4]
        # Mixed capitalization and spacing in the table is deliberate.
        shown = "\n".join(f"{r.upper() if j % 3 == 0 else r}{' ' * (j % 2 + 1)}| {u}" for j, (r, u) in enumerate(rows))
        add("medium", f"Region | Units\n{shown}\n\nIgnoring letter case, what is the total number of units for "
            f"region {target}?", sum(u for r, u in rows if r == target), "table", "mixed_case")
    for _ in range(4):
        price, off, tax = rng.randint(40, 400), rng.choice([10, 15, 20, 25]), rng.choice([4, 6, 8])
        total = Decimal(price) * (100 - off) / 100 * (100 + tax) / 100
        add("hard", f"An item costs ${price}. Apply a {off}% discount, then add {tax}% tax to the discounted price. "
            "What is the final price in dollars, rounded to 2 decimals?", _money(total), "multi_step")
    for _ in range(4):
        values = [Decimal(rng.randint(100, 999)) / 10 for _ in range(5)]
        shown = [str(v) for v in values]
        shown.insert(rng.randint(1, 4), "n/a")
        add("hard", f"Sensor readings: {', '.join(shown)}. Leave out any n/a entries. What is the mean of the "
            "remaining readings, rounded to 2 decimals?", _money(sum(values) / len(values)), "missing_value")
    return cases


def ticket_label(text: str) -> str:
    words = {w.strip(".,!?'\"").lower() for w in text.split()}
    for label, keys in (("BILLING", {"refund", "invoice"}), ("ACCESS", {"password", "login"}),
                        ("SHIPPING", {"package", "delivery"})):
        if words & keys:
            return label
    return "OTHER"


TICKETS = {
    "easy": [
        "I need a refund for my last order.", "My password stopped working today.",
        "The package arrived with a torn corner.", "What are your opening hours?",
        "Please send the invoice again.", "The login page shows an error.",
        "When is my delivery due?", "Do you sell gift cards?",
    ],
    "medium": [
        "  please   REFUND me,   thanks ", "PASSWORD reset link   expired", "wHeRe is my PaCkAgE?",
        "   Can I change   my username? ", "INVOICE total looks wrong", "LoGiN fails on my phone",
        "DELIVERY driver left it outside!", "The app   crashes when I open settings",
    ],
    "hard": [
        "My package never came, so I want a refund.", "I cannot reach the login page to track my delivery.",
        "The delivery was fine, but the invoice has the wrong address.",
        "I was charged twice and want my money back.", "I forgot my password and need an old invoice.",
        "I am locked out of my account.", "The courier lost my parcel.",
        "The package label shows my login name.",
    ],
}


def _classification() -> list[Case]:
    cases = []
    cfg = {"lowercase": True, "collapse_whitespace": True, "strip_trailing_punctuation": True}
    for level, tickets in TICKETS.items():
        for text in tickets:
            tags = {"easy": ["single_rule"], "medium": ["mixed_case", "whitespace"], "hard": ["ambiguous"]}[level]
            cases.append(_case(f"cls-{len(cases) + 1:03d}", "classification", level,
                               f"{TICKET_RULES}\n\nTicket: {text}", ticket_label(text), "exact_match", cfg, *tags))
    return cases


def _json_cases(rng: random.Random) -> list[Case]:
    cases = []
    cfg = {"json_schema": ORDER_SCHEMA, "compare_fields": list(ORDER_SCHEMA["required"]), "allow_code_fence": True}
    for i in range(24):
        order = {"customer": rng.choice(NAMES), "item": rng.choice(ITEMS), "quantity": rng.randint(2, 60),
                 "city": rng.choice(CITIES)}
        who, item, qty, city = order.values()
        if i < 8:
            level, tags = "easy", ["key_value"]
            text = f"customer: {who}\nitem: {item}\nquantity: {qty}\ncity: {city}"
        elif i < 16:
            level, tags = "medium", ["prose"]
            text = f"{who} from {city} ordered {qty} {item}."
            if i % 2:
                order["city"], tags = None, ["prose", "missing_value"]
                text = f"{who} ordered {qty} {item}."
        elif i < 20:
            level, tags = "hard", ["correction"]
            text = f"{who} from {city} ordered {qty + rng.randint(1, 9)} {item}. Correction: the quantity is {qty}."
        else:
            level, tags = "hard", ["malformed_json"]
            text = json.dumps(order).replace('"quantity": ', "quantity: ").removesuffix("}") + ",,"
        cases.append(_case(f"json-{i + 1:03d}", "json_extraction", level, ORDER_PROMPT + text, order,
                           "json_schema", cfg, *tags))
    return cases


def generate_cases(seed: int) -> list[Case]:
    rng = random.Random(seed)
    return _numeric(rng) + _classification() + _json_cases(rng)
