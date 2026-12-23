"""Dataset loading, validation and hashing."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from src import config
from src.schemas import Case, Dataset

FIELDS = list(Case.model_fields)
REQUIRED = [name for name, field in Case.model_fields.items() if field.is_required()]


class DatasetError(ValueError):
    """Carries every problem found, so a user can fix them in one pass."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        extra = f"\n...and {len(problems) - 10} more" if len(problems) > 10 else ""
        super().__init__("\n".join(problems[:10]) + extra)


def _bad_constant(name: str) -> None:
    raise ValueError(f"{name} is not allowed")


def _loads(text: str) -> Any:
    return json.loads(text, parse_constant=_bad_constant)


def dataset_hash(cases: list[Case]) -> str:
    """SHA-256 of canonical content. Row order and the dataset name do not affect it."""
    rows = [c.model_dump(mode="json") for c in sorted(cases, key=lambda c: c.case_id)]
    text = json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode()).hexdigest()


def build_dataset(rows: list[tuple[str, Any]], name: str, source: str = "user") -> Dataset:
    """Validate (location, record) pairs."""
    if not rows:
        raise DatasetError(["The dataset has no cases."])
    if len(rows) > config.MAX_CASES:
        raise DatasetError([f"The dataset has {len(rows)} cases; the limit is {config.MAX_CASES}."])
    problems, cases, seen = [], [], {}
    for where, row in rows:
        try:
            case = Case.model_validate(row)
        except ValidationError as exc:
            for err in exc.errors():
                field = ".".join(map(str, err["loc"])) or "case"
                problems.append(f"{where}, {field}: {err['msg'].removeprefix('Value error, ')}")
            continue
        except RecursionError:
            problems.append(f"{where}: is nested too deeply")
            continue
        if case.case_id in seen:
            problems.append(f"{where}, case_id: duplicate of '{case.case_id}' at {seen[case.case_id]}")
            continue
        seen[case.case_id] = where
        cases.append(case)
    if problems:
        raise DatasetError(problems)
    return Dataset(name=name, source=source, cases=cases, dataset_hash=dataset_hash(cases))


def _read_jsonl(text: str) -> list[tuple[str, Any]]:
    rows, problems = [], []
    for number, line in enumerate(text.split("\n"), 1):
        if line.strip():
            try:
                rows.append((f"Line {number}", _loads(line)))
            except (ValueError, RecursionError) as exc:
                problems.append(f"Line {number}: not valid JSON ({exc})")
    if problems:
        raise DatasetError(problems)
    return rows


def _read_csv(text: str) -> list[tuple[str, Any]]:
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    rows, problems = [], []
    try:
        header = reader.fieldnames or []
        if missing := [f for f in REQUIRED if f not in header]:
            raise DatasetError([f"CSV header is missing: {', '.join(missing)}"])
        for number, raw in enumerate(reader, 1):
            where = f"Data row {number}"
            if None in raw or None in raw.values():
                problems.append(f"{where}: has a different number of columns than the header")
                continue
            row: dict[str, Any] = {k: v for k, v in raw.items() if v != ""}
            for field, empty in (("evaluator_config", {}), ("tags", [])):
                try:
                    row[field] = _loads(raw.get(field) or json.dumps(empty))
                except (ValueError, RecursionError) as exc:
                    problems.append(f"{where}, {field}: must be JSON ({exc})")
            if row.get("evaluator_type") != "exact_match" and "expected" in row:
                try:
                    row["expected"] = _loads(row["expected"])
                except (ValueError, RecursionError) as exc:
                    problems.append(f"{where}, expected: must be JSON ({exc})")
            rows.append((where, row))
    except csv.Error as exc:
        raise DatasetError([f"CSV could not be read: {exc}"]) from exc
    if problems:
        raise DatasetError(problems)
    return rows


def parse_upload(filename: str, content: bytes, source: str = "user") -> Dataset:
    if len(content) > config.MAX_UPLOAD_BYTES:
        raise DatasetError([f"File is larger than {config.MAX_UPLOAD_BYTES:,} bytes."])
    readers = {".jsonl": _read_jsonl, ".csv": _read_csv}
    suffix = Path(filename).suffix.lower()
    if suffix not in readers:
        raise DatasetError([f"Unsupported file type '{suffix or filename}'. Use .jsonl or .csv."])
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DatasetError(["File is not UTF-8 text."]) from exc
    return build_dataset(readers[suffix](text), Path(filename).stem[:80], source)


def load_fixture() -> Dataset:
    data = parse_upload(config.FIXTURE_PATH.name, config.FIXTURE_PATH.read_bytes(), "fixture")
    return data.model_copy(update={"name": "Curated synthetic suite"})


def to_jsonl(cases: list[Case]) -> str:
    return "".join(json.dumps(c.model_dump(mode="json"), ensure_ascii=False) + "\n" for c in cases)


def category_counts(cases: list[Case]) -> dict[str, int]:
    return dict(sorted(Counter(c.category.value for c in cases).items()))
