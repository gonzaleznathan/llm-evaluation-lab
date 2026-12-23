"""Exports. All of them are derived from the stored run and its outcomes."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from src import config
from src.core.datasets import category_counts, dataset_hash
from src.core.evaluators import parse_number
from src.core.metrics import BOOTSTRAP_REPLICATES, BOOTSTRAP_SEED, all_comparisons, headline, summarize
from src.schemas import Dataset, Outcome, Run
from src.storage import Storage

CSV_FIELDS = list(Outcome.model_fields)
SIMULATED_NOTE = "SIMULATED: rule-based programs, not AI models. Latency, tokens and prices are simulated."


def _cell(value: Any) -> Any:
    """Spreadsheets run text that starts like a formula, so model output gets a leading apostrophe."""
    if isinstance(value, str) and value.lstrip()[:1] in tuple("=+-@") and parse_number(value) is None:
        return "'" + value
    return value


def outcomes_csv(outcomes: list[Outcome]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for o in outcomes:
        row = o.model_dump(mode="json")
        row["parsed_value"] = None if o.parsed_value is None else json.dumps(o.parsed_value, ensure_ascii=False)
        writer.writerow({k: _cell(v) for k, v in row.items()})
    return out.getvalue()


def manifest(run: Run, dataset: Dataset, outcomes: list[Outcome]) -> dict[str, Any]:
    chosen = set(run.config.case_ids)
    return {
        **run.model_dump(mode="json", exclude={"recorded"}),
        "mode": "simulated offline demo" if run.simulated else "live",
        "rows_requested": run.config.rows_requested,
        "rows_completed": len(outcomes),
        "status_counts": {m: dict(sorted(Counter(o.status.value for o in outcomes if o.model_id == m).items()))
                          for m in run.config.model_ids},
        "category_counts": category_counts([c for c in dataset.cases if c.case_id in chosen]),
        "analysis": {"bootstrap_replicates": BOOTSTRAP_REPLICATES, "bootstrap_seed": BOOTSTRAP_SEED},
        "summary": [s.as_dict() for s in summarize(run, dataset.cases, outcomes)],
        "comparisons": [c.as_dict() for c in all_comparisons(run, outcomes)],
    }


def manifest_json(run: Run, dataset: Dataset, outcomes: list[Outcome]) -> str:
    return json.dumps(manifest(run, dataset, outcomes), indent=2, ensure_ascii=False) + "\n"


def percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def milliseconds(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.0f} ms"


def dollars(value: float | None) -> str:
    return "unknown" if value is None else f"${value:.6f}".rstrip("0").rstrip(".")


def _table(header: list[str], rows: list[list[Any]]) -> str:
    def line(cells: list[Any]) -> str:
        return "| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in cells) + " |"
    return "\n".join([line(header), "|" + "---|" * len(header), *map(line, rows)])


def markdown_report(run: Run, dataset: Dataset, outcomes: list[Outcome]) -> str:
    cfg, summaries, pairs = run.config, summarize(run, dataset.cases, outcomes), all_comparisons(run, outcomes)
    categories = sorted({k for s in summaries for k in s.category_accuracy})
    parts = [f"# Experiment report: {run.run_id}", ""]
    if run.simulated:
        parts += [f"> **{SIMULATED_NOTE}**", ""]
    if len(outcomes) < cfg.rows_requested:
        parts += [f"> **Incomplete run:** {len(outcomes)} of {cfg.rows_requested} planned results were recorded.", ""]
    parts += [
        "## Finding", "", headline(run, outcomes), "", "## Methods", "",
        f"- **Dataset:** {dataset.name}, {len(cfg.case_ids)} cases, SHA-256 `{cfg.dataset_hash}`",
        f"- **Status:** {run.status.value}" + (f" ({run.note})" if run.note else ""),
        f"- **Started / finished:** {run.started_at} / {run.completed_at or 'not finished'}",
        f"- **Settings:** {cfg.trials} trial(s), temperature {cfg.temperature:g}, seed {cfg.seed}, "
        f"up to {cfg.max_output_tokens} output tokens, {cfg.timeout_s:g} s timeout",
        f"- **Computer:** {run.environment.get('chip') or run.environment.get('system', 'unknown')}",
        f"- **Scoring version:** {cfg.evaluator_version}",
        f"- **Uncertainty:** paired bootstrap over cases, {BOOTSTRAP_REPLICATES:,} replicates, seed {BOOTSTRAP_SEED}", "",
        "## Results", "",
        _table(["Model", "Planned", "Attempted", "Scored", "Correct", "Covered-case accuracy", "All-attempt success",
                "Valid JSON", "p50", "p95", "Cost"],
               [[s.model_id, s.requested, s.attempted, s.scored, s.correct, percent(s.covered_accuracy),
                 percent(s.all_attempt_success), f"{s.json_valid}/{s.json_replies}", milliseconds(s.latency_p50_ms),
                 milliseconds(s.latency_p95_ms), dollars(s.cost_usd)] for s in summaries]), "",
        "Covered-case accuracy ignores failed requests. All-attempt success counts them against the model.", "",
        "### Accuracy by category", "",
        _table(["Model", *categories],
               [[s.model_id, *(f"{percent(s.category_accuracy[k])} (n={s.category_scored[k]})" for k in categories)]
                for s in summaries]), "",
        "### Result counts", "",
        _table(["Model", *summaries[0].status_counts], [[s.model_id, *s.status_counts.values()] for s in summaries]), "",
        "## Paired comparisons", "",
    ]
    if not pairs:
        parts.append("Only one model was run.")
    for p in pairs:
        parts.append(f"**{p.model_b} minus {p.model_a}:** " + (p.note if p.difference is None else (
            f"{p.difference * 100:+.1f} points, 95% interval {p.ci_low * 100:+.1f} to {p.ci_high * 100:+.1f}, "
            f"{p.pairs} shared cases, {p.excluded} excluded. ") + (p.mcnemar_note or (
                f"McNemar exact p = {p.mcnemar_p:.4g} ({p.only_a_correct} cases only the first got right, "
                f"{p.only_b_correct} only the second)."))))
        parts.append("")
    if len(pairs) > 1:
        parts += ["These are several exploratory comparisons without multiple-testing correction.", ""]
    parts += [
        "## Caveats", "",
        "- Synthetic cases do not represent real-world use, and this suite can only detect fairly large differences.",
        "- The interval reflects which cases were chosen, not changes between model versions or computers.",
        "- Failed requests are left out of paired differences, which can favor a model that fails on hard cases.",
        "- Valid JSON means the structure was right, not that the values were.",
        "- Latency depends on this computer and what else it was running.",
    ]
    if cfg.prices:
        parts += ["", "Price sources:", ""] + [
            f"- {m}: {cfg.prices[m].source} ({cfg.prices[m].as_of})" for m in cfg.model_ids if m in cfg.prices]
    return "\n".join(parts) + "\n"


def bundle_json(run: Run, dataset: Dataset, outcomes: list[Outcome]) -> str:
    """Everything needed to reopen a run elsewhere."""
    body = {"format": 1, "run": run.model_dump(mode="json"), "dataset": dataset.model_dump(mode="json"),
            "outcomes": [o.model_dump(mode="json") for o in outcomes]}
    return json.dumps(body, ensure_ascii=False, indent=1) + "\n"


def load_bundle(text: str) -> tuple[Run, Dataset, list[Outcome]]:
    try:
        body = json.loads(text)
        run, dataset = Run.model_validate(body["run"]), Dataset.model_validate(body["dataset"])
        outcomes = [Outcome.model_validate(o) for o in body["outcomes"]]
    except (ValueError, KeyError, TypeError, ValidationError) as exc:
        raise ValueError("Not a readable saved run") from exc
    if dataset_hash(dataset.cases) != dataset.dataset_hash or run.config.dataset_hash != dataset.dataset_hash:
        raise ValueError("The saved run's dataset does not match its hash")
    planned = {(m, c, t) for m in run.config.model_ids for c in run.config.case_ids for t in range(run.config.trials)}
    keys = [(o.model_id, o.case_id, o.trial_index) for o in outcomes]
    if len(set(keys)) != len(keys) or not set(keys) <= planned or any(o.run_id != run.run_id for o in outcomes):
        raise ValueError("The saved run's outcomes do not match its configuration")
    return run.model_copy(update={"recorded": True}), dataset, outcomes


def import_saved_runs(storage: Storage, folder: Path | None = None) -> list[str]:
    """Load recorded benchmarks shipped with the project. Returns problems instead of raising."""
    problems = []
    for path in sorted((folder or config.SAVED_RUNS_DIR).glob("*.json")):
        try:
            storage.import_run(*load_bundle(path.read_text(encoding="utf-8")))
        except ValueError as exc:
            problems.append(f"{path.name}: {exc}")
    return problems


def write_exports(folder: Path, run: Run, dataset: Dataset, outcomes: list[Outcome]) -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    files = {"outcomes.csv": outcomes_csv(outcomes), "manifest.json": manifest_json(run, dataset, outcomes),
             "report.md": markdown_report(run, dataset, outcomes), "bundle.json": bundle_json(run, dataset, outcomes)}
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return {name: folder / name for name in files}
