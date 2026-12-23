"""Pure scoring functions. No I/O, no model calls."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator

from src.schemas import Case, EvaluatorType, ExactConfig, JsonConfig, NumericConfig, Status

EVALUATOR_VERSION = "1.0.0"

_NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?(?:[eE][+-]?\d{1,3})?")
_FENCE = re.compile(r"\A```(?:json)?[ \t]*\n(.*)\n```\Z", re.DOTALL | re.IGNORECASE)


@dataclass(frozen=True)
class Evaluation:
    status: Status
    parsed_value: Any
    reason: str
    schema_valid: bool | None = None  # only set for json_schema cases

    @property
    def passed(self) -> bool:
        return self.status is Status.CORRECT


def normalize(text: str, cfg: ExactConfig) -> str:
    """Outer whitespace is always ignored; everything else is opt-in."""
    text = text.strip()
    if cfg.collapse_whitespace:
        text = " ".join(text.split())
    if cfg.lowercase:
        text = text.casefold()
    if cfg.strip_trailing_punctuation:
        text = text.rstrip(".!?,;: ")
    return text


def parse_number(text: str) -> float | None:
    """Accept a reply that is only a number, optionally with $ and thousands separators."""
    text = text.strip()
    sign = ""
    if text[:1] in "+-" and text[1:2] == "$":
        sign, text = text[0], text[1:]
    text = sign + text.removeprefix("$")
    if not any(c.isdigit() for c in text) or not _NUMBER.fullmatch(text):
        return None
    try:
        value = float(text.replace(",", ""))
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def within_tolerance(pred: float, expected: float, cfg: NumericConfig) -> bool:
    return abs(pred - expected) <= max(cfg.atol, cfg.rtol * abs(expected))


def strict_equal(a: Any, b: Any) -> bool:
    """JSON equality: 5 equals 5.0, but true does not equal 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(strict_equal(x, y) for x, y in zip(a, b, strict=True))
    return a == b


def _bad_constant(name: str) -> None:
    raise ValueError(f"{name} is not valid JSON")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("number is out of range")
    return value


def _exact(case: Case, response: str) -> Evaluation:
    cfg = ExactConfig.model_validate(case.evaluator_config)
    got, want = normalize(response, cfg), normalize(case.expected, cfg)
    if not got:
        return Evaluation(Status.INVALID, None, "Reply was empty")
    if got == want:
        return Evaluation(Status.CORRECT, got, "Matches after configured normalization")
    return Evaluation(Status.WRONG, got, f"Expected {want!r}")


def _numeric(case: Case, response: str) -> Evaluation:
    cfg = NumericConfig.model_validate(case.evaluator_config)
    value = parse_number(response)
    if value is None:
        return Evaluation(Status.INVALID, None, "Reply is not a single plain number")
    if within_tolerance(value, float(case.expected), cfg):
        return Evaluation(Status.CORRECT, value, "Within tolerance")
    return Evaluation(Status.WRONG, value, f"Expected {case.expected}, off by {abs(value - case.expected):g}")


def _json(case: Case, response: str) -> Evaluation:
    cfg = JsonConfig.model_validate(case.evaluator_config)
    text = response.strip()
    if cfg.allow_code_fence and (match := _FENCE.match(text)):
        text = match.group(1)
    try:
        value = json.loads(text, parse_constant=_bad_constant, parse_float=_finite_float)
    except (ValueError, RecursionError) as exc:
        return Evaluation(Status.INVALID, None, f"Reply is not valid JSON: {exc}"[:300], False)
    errors = sorted(Draft202012Validator(cfg.json_schema).iter_errors(value), key=lambda e: list(map(str, e.path)))
    if errors:
        where = ".".join(map(str, errors[0].path)) or "top level"
        message = f"Does not match the schema at {where}: {errors[0].message}"
        return Evaluation(Status.INVALID, value, message[:300], False)
    wrong = [
        f for f in cfg.compare_fields
        if not isinstance(value, dict) or f not in value or not strict_equal(value[f], case.expected[f])
    ]
    if wrong:
        return Evaluation(Status.WRONG, value, f"Valid structure, wrong value in: {', '.join(wrong)}", True)
    reason = "Valid structure and all compared fields match" if cfg.compare_fields else (
        "Valid structure only; no field values were checked"
    )
    return Evaluation(Status.CORRECT, value, reason, True)


def evaluate(case: Case, response: str) -> Evaluation:
    scorers = {EvaluatorType.EXACT: _exact, EvaluatorType.NUMERIC: _numeric, EvaluatorType.JSON: _json}
    return scorers[case.evaluator_type](case, response)
