"""Typed records shared by every module."""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Any, Literal

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src import config


class Category(StrEnum):
    NUMERIC = "numeric_qa"
    CLASSIFICATION = "classification"
    JSON = "json_extraction"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class EvaluatorType(StrEnum):
    EXACT = "exact_match"
    NUMERIC = "numeric_tolerance"
    JSON = "json_schema"


class Status(StrEnum):
    CORRECT = "correct"
    WRONG = "wrong"
    INVALID = "invalid"  # a reply arrived but could not be parsed as the required type
    TIMEOUT = "timeout"
    PROVIDER_ERROR = "provider_error"
    EVALUATOR_ERROR = "evaluator_error"


class RunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    BUDGET_STOPPED = "budget_stopped"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class ExactConfig(Strict):
    lowercase: bool = False
    collapse_whitespace: bool = False
    strip_trailing_punctuation: bool = False


class NumericConfig(Strict):
    atol: float = Field(default=0.0, ge=0)
    rtol: float = Field(default=0.0, ge=0)


class JsonConfig(Strict):
    json_schema: dict[str, Any]
    compare_fields: list[str] = Field(default_factory=list)
    allow_code_fence: bool = False

    @field_validator("json_schema")
    @classmethod
    def safe_schema(cls, schema: dict[str, Any]) -> dict[str, Any]:
        _reject_unsafe_keywords(schema)
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as exc:
            raise ValueError(f"not a valid JSON Schema: {exc.message}") from exc
        return schema


def _reject_unsafe_keywords(node: Any, depth: int = 0) -> None:
    """References can trigger network lookups and patterns can hang; uploads need neither."""
    if depth > 20:
        raise ValueError("JSON Schema is nested too deeply (maximum 20 levels)")
    if isinstance(node, dict):
        for key, value in node.items():
            is_text = isinstance(value, str)
            if (key in {"$ref", "$dynamicRef", "pattern"} and is_text) or key == "patternProperties":
                raise ValueError(f"JSON Schema keyword '{key}' is not supported")
            _reject_unsafe_keywords(value, depth + 1)
    elif isinstance(node, list):
        for value in node:
            _reject_unsafe_keywords(value, depth + 1)


CONFIG_TYPES: dict[EvaluatorType, type[Strict]] = {
    EvaluatorType.EXACT: ExactConfig,
    EvaluatorType.NUMERIC: NumericConfig,
    EvaluatorType.JSON: JsonConfig,
}


class Case(Strict):
    case_id: str = Field(min_length=1, max_length=100)
    category: Category
    difficulty: Difficulty | None = None
    input: str = Field(min_length=1)
    expected: Any
    evaluator_type: EvaluatorType
    evaluator_config: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)

    @field_validator("input")
    @classmethod
    def input_size(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        if len(value.encode("utf-8", "replace")) > config.MAX_INPUT_BYTES:
            raise ValueError(f"is larger than {config.MAX_INPUT_BYTES} bytes")
        return value

    @model_validator(mode="after")
    def expected_matches_evaluator(self) -> Case:
        parsed = CONFIG_TYPES[self.evaluator_type].model_validate(self.evaluator_config)
        if self.evaluator_type == EvaluatorType.EXACT:
            if not isinstance(self.expected, str) or not self.expected.strip():
                raise ValueError("expected must be non-empty text for exact_match")
        elif self.evaluator_type == EvaluatorType.NUMERIC:
            number = isinstance(self.expected, int | float) and not isinstance(self.expected, bool)
            if not number or not math.isfinite(self.expected):
                raise ValueError("expected must be a finite number for numeric_tolerance")
        else:
            errors = list(Draft202012Validator(parsed.json_schema).iter_errors(self.expected))
            if errors:
                raise ValueError(f"expected does not satisfy its own json_schema: {errors[0].message}")
            if parsed.compare_fields:
                if not isinstance(self.expected, dict):
                    raise ValueError("compare_fields needs expected to be a JSON object")
                missing = [f for f in parsed.compare_fields if f not in self.expected]
                if missing:
                    raise ValueError(f"compare_fields missing from expected: {', '.join(missing)}")
        return self


class Dataset(BaseModel):
    name: str
    source: Literal["fixture", "user"]
    cases: list[Case]
    dataset_hash: str


class Price(Strict):
    input_per_million: float = Field(ge=0)
    output_per_million: float = Field(ge=0)
    source: str = Field(min_length=1, max_length=300)
    as_of: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class Budget(Strict):
    max_requests: int = Field(ge=1, le=config.MAX_REQUESTS)
    max_tokens: int = Field(ge=1, le=config.MAX_TOKENS)
    max_cost_usd: float | None = Field(default=None, ge=0)


class RunConfig(Strict):
    """Everything that defines an experiment. Saved before the first request and never changed."""

    model_ids: list[str] = Field(min_length=1, max_length=config.MAX_MODELS)
    dataset_name: str
    dataset_hash: str
    case_ids: list[str] = Field(min_length=1, max_length=config.MAX_CASES)
    trials: int = Field(default=1, ge=1, le=config.MAX_TRIALS)
    temperature: float = Field(default=0.0, ge=0, le=2)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    max_output_tokens: int = Field(default=256, ge=1, le=config.MAX_OUTPUT_TOKENS)
    timeout_s: float = Field(default=60, gt=0, le=600)
    max_retries: int = Field(default=1, ge=0, le=2)
    budget: Budget
    prices: dict[str, Price] = Field(default_factory=dict)
    evaluator_version: str

    @model_validator(mode="after")
    def consistent(self) -> RunConfig:
        if len(set(self.model_ids)) != len(self.model_ids):
            raise ValueError("each model can be selected only once")
        if len({m.startswith("offline/") for m in self.model_ids}) > 1:
            raise ValueError("simulated baselines and real models cannot be mixed in one run")
        if len(set(self.case_ids)) != len(self.case_ids):
            raise ValueError("case IDs must be unique")
        unpriced = [m for m in self.model_ids if m not in self.prices]
        if self.budget.max_cost_usd is not None and unpriced:
            raise ValueError(f"a cost limit cannot be enforced without prices for: {', '.join(unpriced)}")
        return self

    @property
    def rows_requested(self) -> int:
        return len(self.model_ids) * len(self.case_ids) * self.trials


class Run(BaseModel):
    run_id: str
    config: RunConfig
    status: RunStatus
    started_at: str
    completed_at: str | None = None
    environment: dict[str, Any] = Field(default_factory=dict)
    model_details: dict[str, dict[str, Any]] = Field(default_factory=dict)
    note: str | None = None
    recorded: bool = False  # imported from a saved file rather than executed in this database
    owner_pid: int | None = Field(default=None, exclude=True)

    @property
    def simulated(self) -> bool:
        return all(m.startswith("offline/") for m in self.config.model_ids)


class Outcome(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    case_id: str
    model_id: str
    trial_index: int = Field(ge=0)
    status: Status
    response: str | None = None
    parsed_value: Any = None
    passed: bool | None = None
    schema_valid: bool | None = None
    evaluator_reason: str | None = None
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    provider_error: str | None = None
    finish_reason: str | None = None
    attempts: int = 1
    simulated: bool = False
