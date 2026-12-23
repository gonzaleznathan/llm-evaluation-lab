"""Streamlit screens. They show and collect data; all calculation lives in src/core."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from src import config
from src.core import datasets, metrics, reports
from src.core.budget import load_prices
from src.core.evaluators import EVALUATOR_VERSION
from src.core.reports import dollars, milliseconds, percent
from src.core.runners import Runner, upper_bounds
from src.providers import OFFLINE_IDS, ProviderError, default_adapters
from src.schemas import Budget, Dataset, Difficulty, Outcome, Price, Run, RunConfig, RunStatus, Status
from src.storage import Storage
from src.ui import charts
from src.ui.charts import CATEGORY_NAMES, label
from src.ui.manager import RunManager

STATUS_TEXT = {
    Status.CORRECT: "✓ Correct",
    Status.WRONG: "✗ Wrong",
    Status.INVALID: "⚠ Invalid format",
    Status.TIMEOUT: "⏱ Timeout",
    Status.PROVIDER_ERROR: "⛔ Provider error",
    Status.EVALUATOR_ERROR: "⛔ Scoring error",
}
RUN_TEXT = {
    RunStatus.RUNNING: "● Running",
    RunStatus.COMPLETED: "✓ Completed",
    RunStatus.CANCELLED: "■ Cancelled",
    RunStatus.BUDGET_STOPPED: "■ Stopped at budget",
    RunStatus.FAILED: "✗ Failed",
    RunStatus.INTERRUPTED: "■ Interrupted",
}
STARTER = [
    {
        "case_id": "my-001",
        "category": "classification",
        "difficulty": "easy",
        "input": "Reply with only YES or NO: is 7 odd?",
        "expected": "YES",
        "evaluator_type": "exact_match",
        "evaluator_config": '{"lowercase": true}',
    },
    {
        "case_id": "my-002",
        "category": "numeric_qa",
        "difficulty": "easy",
        "input": "What is 12 * 12? Reply with only the number.",
        "expected": "144",
        "evaluator_type": "numeric_tolerance",
        "evaluator_config": '{"atol": 0}',
    },
]


# ---------- shared state ----------


@st.cache_resource
def manager() -> RunManager:
    return RunManager()


@st.cache_resource
def adapters() -> dict:
    return default_adapters()


@st.cache_resource
def _local_storage(path: str) -> Storage:
    db = Storage(Path(path))
    db.mark_interrupted()
    return db


def storage() -> Storage:
    if config.public_demo():
        # A visitor's data lives in a temporary folder that is removed with their session.
        if "temp_dir" not in st.session_state:
            st.session_state.temp_dir = tempfile.TemporaryDirectory(prefix="llm-lab-")
        db = Storage(Path(st.session_state.temp_dir.name) / "lab.sqlite3")
    else:
        db = _local_storage(str(config.db_path()))
    if "saved_loaded" not in st.session_state:
        st.session_state.saved_problems = reports.import_saved_runs(db)
        st.session_state.saved_loaded = True
    return db


def active_job(db: Storage):
    return manager().current(str(db.path))


def go_to(page: str, run_id: str | None = None) -> None:
    st.session_state.goto = page
    if run_id:
        st.session_state.run_id = run_id
    st.rerun()


@st.cache_data
def fixture() -> Dataset:
    return datasets.load_fixture()


def all_datasets(db: Storage) -> dict[str, Dataset]:
    data = {fixture().dataset_hash: fixture()}
    return data | {d.dataset_hash: d for d in db.user_datasets()}


def dataset_label(data: Dataset) -> str:
    kind = "Fixture" if data.source == "fixture" else "Your data"
    return f"[{kind}] {data.name} · {len(data.cases)} cases · {data.dataset_hash[:8]}"


def run_label(run: Run) -> str:
    kind = "Simulated" if run.simulated else "Real models"
    saved = " · saved benchmark" if run.recorded else ""
    return f"{run.started_at[:16].replace('T', ' ')} UTC · {kind}{saved} · {' vs '.join(m.split('/', 1)[1] for m in run.config.model_ids)}"


def choose_run(db: Storage) -> tuple[Run, Dataset, list[Outcome]] | None:
    runs = {r.run_id: r for r in db.list_runs()}
    if not runs:
        st.info("No experiments yet. Load the demo from Overview, or start one in Run experiment.")
        if st.button("Go to Overview"):
            go_to("Overview")
        return None
    ids = list(runs)
    wanted = st.session_state.get("run_id")
    picked = st.selectbox(
        "Experiment", ids, index=ids.index(wanted) if wanted in ids else 0, format_func=lambda i: run_label(runs[i])
    )
    st.session_state.run_id = picked
    run = runs[picked]
    return run, db.get_dataset(run.config.dataset_hash), db.outcomes(picked)


def run_banner(run: Run, outcomes: list[Outcome]) -> None:
    if run.simulated:
        st.warning(reports.SIMULATED_NOTE, icon="🧪")
    elif run.recorded:
        where = run.environment.get("chip") or "another computer"
        st.info(f"Real models, recorded on {run.started_at[:10]} on {where}. These are saved results, not a live run.", icon="💾")
    if len(outcomes) < run.config.rows_requested or run.status != RunStatus.COMPLETED:
        note = f" {run.note}." if run.note else ""
        st.warning(f"{RUN_TEXT[run.status]}: {len(outcomes)} of {run.config.rows_requested} planned results recorded.{note}")


# ---------- Overview ----------


def start_demo(db: Storage) -> None:
    data = fixture()
    cfg = RunConfig(
        model_ids=OFFLINE_IDS,
        dataset_name=data.name,
        dataset_hash=data.dataset_hash,
        case_ids=[c.case_id for c in data.cases],
        budget=Budget(max_requests=500, max_tokens=500_000),
        prices={k: v for k, v in load_prices().items() if k in OFFLINE_IDS},
        evaluator_version=EVALUATOR_VERSION,
    )
    run = manager().start(Runner(db, adapters()), cfg, data)
    st.session_state.run_id = run.run_id


def featured(runs: list[Run]) -> Run | None:
    real = [r for r in runs if not r.simulated and r.status == RunStatus.COMPLETED]
    return next((r for r in real if r.recorded), None) or (real[0] if real else None)


def overview(db: Storage) -> None:
    st.title("LLM Evaluation Lab")
    st.write(
        "Ask AI models the same questions with known answers, score every reply, and see how sure we can be about the difference."
    )
    runs = db.list_runs()
    best = featured(runs)
    with st.container(border=True):
        if best:
            data, outcomes = db.get_dataset(best.config.dataset_hash), db.outcomes(best.run_id)
            source = "Saved benchmark" if best.recorded else "Latest real-model run"
            st.caption(f"{source.upper()} · {best.started_at[:10]} · {best.environment.get('chip') or 'unknown computer'}")
            st.subheader(metrics.headline(best, outcomes))
            summaries = metrics.summarize(best, data.cases, outcomes)
            for column, s in zip(st.columns(len(summaries)), summaries, strict=True):
                column.metric(
                    label(s.model_id),
                    percent(s.covered_accuracy),
                    help="Covered-case accuracy: the share of scored cases answered correctly",
                )
                column.caption(f"{s.correct} of {s.attempted} attempts correct · typical reply {milliseconds(s.latency_p50_ms)}")
            if st.button("Explore these results", type="primary"):
                go_to("Compare", best.run_id)
        else:
            st.subheader("No real-model benchmark has been saved yet")
            st.write("The offline demo below works now. It uses two simple rule-based programs, not AI models.")
        if st.button(
            "Load demo",
            type="secondary" if best else "primary",
            disabled=active_job(db) is not None,
            help="Runs two simulated baselines on the curated suite. No network or AI model is used.",
        ):
            start_demo(db)
            go_to("Run experiment")

    st.subheader("Experiments")
    if runs:
        rows = []
        for r in runs:
            counts = db.outcome_counts(r.run_id)
            failed = sum(counts.get(s.value, 0) for s in (Status.TIMEOUT, Status.PROVIDER_ERROR, Status.EVALUATOR_ERROR))
            rows.append(
                {
                    "Started (UTC)": r.started_at[:16].replace("T", " "),
                    "Status": RUN_TEXT[r.status],
                    "Type": "Simulated" if r.simulated else "Real models",
                    "Models": " vs ".join(m.split("/", 1)[1] for m in r.config.model_ids),
                    "Cases": len(r.config.case_ids),
                    "Planned": r.config.rows_requested,
                    "Scored": sum(counts.values()) - failed,
                    "Failed requests": failed,
                }
            )
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    else:
        st.caption("Nothing has been run yet.")
    for problem in st.session_state.get("saved_problems", []):
        st.error(f"A saved run could not be loaded: {problem}")

    left, right = st.columns(2)
    with left, st.expander("How it works", expanded=not runs):
        st.markdown("""
1. **Questions with known answers.** The curated suite has 72 synthetic cases. Answers are calculated from source records or written rules, never by an AI.
2. **Frozen settings.** Models, limits and the dataset fingerprint are saved before the first request.
3. **Automatic scoring.** Replies are checked by exact match, numeric tolerance, or JSON structure plus field values.
4. **Paired comparison.** Models are compared on the same cases, with a 95% bootstrap interval showing the uncertainty.
5. **Nothing hidden.** Timeouts and errors stay visible and count against all-attempt success.
""")
    with right, st.expander("Limitations", expanded=not runs):
        st.markdown("""
- Synthetic questions do not represent real-world work.
- 72 cases can show large differences between models, not small ones.
- Speed applies only to the computer that ran the test.
- Results describe one version of each model on one day.
- The offline baselines are simple programs, not AI models.
""")


# ---------- Dataset builder ----------


def show_errors(exc: datasets.DatasetError) -> None:
    st.error("The dataset was not saved. Fix these problems and try again:")
    st.code(
        "\n".join(exc.problems[:20]) + (f"\n...and {len(exc.problems) - 20} more" if len(exc.problems) > 20 else ""),
        language=None,
    )


def save_user_dataset(db: Storage, data: Dataset) -> None:
    db.save_dataset(data)
    st.session_state.flash = f"Saved '{data.name}' with {len(data.cases)} cases."
    st.rerun()


def filter_cases(data: Dataset, key: str) -> list:
    left, right = st.columns(2)
    categories = left.multiselect(
        "Category",
        sorted({c.category.value for c in data.cases}),
        key=f"{key}_category",
        format_func=lambda k: CATEGORY_NAMES[k],
        placeholder="All categories",
    )
    levels = right.multiselect("Difficulty", [d.value for d in Difficulty], key=f"{key}_difficulty", placeholder="All levels")
    return [c for c in data.cases if (not categories or c.category in categories) and (not levels or c.difficulty in levels)]


def dataset_builder(db: Storage) -> None:
    st.title("Dataset builder")
    browse, upload, custom = st.tabs(["Browse", "Upload a file", "Write your own"])
    with browse:
        options = all_datasets(db)
        data = options[st.selectbox("Dataset", list(options), format_func=lambda h: dataset_label(options[h]))]
        st.caption(
            "Synthetic fixture shipped with the project."
            if data.source == "fixture"
            else (
                "Added by you for this session only."
                if config.public_demo()
                else "Added by you and stored only on this computer."
            )
        )
        columns = st.columns(1 + len(datasets.category_counts(data.cases)))
        columns[0].metric("Cases", len(data.cases))
        for column, (name, count) in zip(columns[1:], datasets.category_counts(data.cases).items(), strict=True):
            column.metric(CATEGORY_NAMES[name], count)
        cases = filter_cases(data, "browse")
        st.caption(f"Showing {len(cases)} of {len(data.cases)} cases")
        if cases:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Case": c.case_id,
                            "Category": CATEGORY_NAMES[c.category],
                            "Difficulty": c.difficulty,
                            "Prompt": c.input,
                            "Expected": json.dumps(c.expected, ensure_ascii=False),
                            "Scoring": c.evaluator_type.value,
                            "Tags": ", ".join(c.tags),
                        }
                        for c in cases
                    ]
                ),
                hide_index=True,
                height=320,
            )
            chosen = st.selectbox("Read one case in full", cases, format_func=lambda c: c.case_id)
            st.code(chosen.input, language=None, wrap_lines=True)
            st.write("Expected answer")
            st.code(json.dumps(chosen.expected, ensure_ascii=False, indent=2), language="json")
        with st.expander("Provenance"):
            st.code(f"SHA-256 {data.dataset_hash}", language=None)
            if data.source == "fixture":
                st.write(
                    f"Generated by scripts/generate_fixtures.py with seed {config.FIXTURE_SEED}. "
                    "Gold answers come from source records and fixed rules. No AI model wrote or checked them."
                )
        st.download_button("Download as JSONL", datasets.to_jsonl(data.cases), f"{data.name}.jsonl", "application/x-ndjson")
    with upload:
        st.write(f"Use a .jsonl or .csv file with up to {config.MAX_CASES} cases and 1 MB. Avoid confidential or personal data.")
        st.caption(
            "Files are checked and stored locally. They are sent to a model only if you run an experiment on them. "
            "Live mode uses Ollama on this computer."
            if not config.public_demo()
            else "Uploads are kept in a temporary folder for this session only."
        )
        with st.expander("Required columns"):
            st.markdown(
                "`case_id`, `category` (numeric_qa, classification, json_extraction), `input`, `expected`, "
                "`evaluator_type` (exact_match, numeric_tolerance, json_schema). Optional: `difficulty`, "
                "`evaluator_config`, `tags`. The downloadable curated suite is a complete example."
            )
        file = st.file_uploader("Dataset file", type=["jsonl", "csv"])
        if file:
            try:
                data = datasets.parse_upload(file.name, file.getvalue())
            except datasets.DatasetError as exc:
                show_errors(exc)
            else:
                st.success(f"Valid: {len(data.cases)} cases")
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Case": c.case_id,
                                "Category": c.category.value,
                                "Prompt": c.input,
                                "Expected": json.dumps(c.expected),
                            }
                            for c in data.cases[:20]
                        ]
                    ),
                    hide_index=True,
                )
                if st.button("Save dataset", type="primary"):
                    save_user_dataset(db, data)
    with custom:
        st.write("Edit the rows below, or add your own at the bottom of the table.")
        name = st.text_input("Dataset name", "My cases", max_chars=60)
        table = st.data_editor(
            pd.DataFrame(STARTER),
            num_rows="dynamic",
            hide_index=True,
            key="custom_rows",
            column_config={
                "category": st.column_config.SelectboxColumn(options=list(CATEGORY_NAMES), required=True),
                "difficulty": st.column_config.SelectboxColumn(options=[d.value for d in Difficulty]),
                "evaluator_type": st.column_config.SelectboxColumn(
                    options=["exact_match", "numeric_tolerance", "json_schema"], required=True
                ),
                "evaluator_config": st.column_config.TextColumn("evaluator_config (JSON)"),
            },
        )
        if st.button("Check and save", type="primary"):
            try:
                data = datasets.parse_upload("custom.csv", table.to_csv(index=False).encode())
                save_user_dataset(db, data.model_copy(update={"name": name.strip() or "My cases"}))
            except datasets.DatasetError as exc:
                show_errors(exc)

    with st.expander("Clear my data"):
        st.write("Deletes datasets you added and every experiment run here. The curated suite and saved benchmarks stay.")
        sure = st.checkbox("I understand this cannot be undone")
        if st.button("Delete my data", disabled=not sure or active_job(db) is not None):
            db.clear_user_data()
            for key in ("saved_loaded", "run_id"):
                st.session_state.pop(key, None)
            st.session_state.flash = "Your data was deleted."
            st.rerun()


# ---------- Run experiment ----------


@st.fragment(run_every=1)
def progress_panel(db: Storage) -> None:
    job = active_job(db)
    if job is None:
        st.rerun()  # finished: redraw the whole page
    done, total = sum(db.outcome_counts(job.run.run_id).values()), job.run.config.rows_requested
    st.progress(min(1.0, done / total), text=f"{done} of {total} results. A real model may need a minute to load first.")
    if st.button("Stop after the current request", disabled=job.cancel.is_set()):
        job.cancel.set()
        st.rerun(scope="fragment")


def live_models() -> list[str]:
    st.caption("Live mode uses models installed in Ollama on this computer. It is free and needs no API key.")
    try:
        ready = adapters()["ollama"].available()
    except ProviderError as exc:
        st.error(str(exc))
        return []
    if missing := [m for m in config.ollama_models() if m not in ready]:
        st.info(f"Not installed yet: {', '.join(missing)}. Install a model by running this in a terminal:")
        st.code("\n".join(f"ollama pull {m}" for m in missing), language="bash")
    return [f"ollama/{m}" for m in ready]


def price_editor(models: list[str]) -> dict[str, Price]:
    known = load_prices()
    st.caption("US dollars per million tokens. Leave a price empty if you do not know it; the cost then shows as unknown.")
    rows = pd.DataFrame(
        [
            {
                "model": m,
                **(
                    known[m].model_dump()
                    if m in known
                    else {"input_per_million": None, "output_per_million": None, "source": "", "as_of": ""}
                ),
            }
            for m in models
        ]
    )
    edited = st.data_editor(rows, hide_index=True, disabled=["model"], key=f"prices_{'_'.join(models)}")
    prices = {}
    for row in edited.to_dict("records"):
        if pd.notna(row["input_per_million"]) and pd.notna(row["output_per_million"]):
            model = row.pop("model")
            prices[model] = Price.model_validate(row)
    return prices


def validation_text(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(map(str, e['loc'])) or 'settings'}: {e['msg'].removeprefix('Value error, ')}" for e in exc.errors()
    )


def run_experiment(db: Storage) -> None:
    st.title("Run experiment")
    if active_job(db):
        st.session_state.watching = True
        progress_panel(db)
        return
    if (last := st.session_state.get("run_id")) and (run := db.get_run(last)) and not run.recorded:
        message = f"Last experiment: {RUN_TEXT[run.status]}." + (f" {run.note}." if run.note else "")
        (st.success if run.status == RunStatus.COMPLETED else st.warning)(message)
        if st.button("See results", type="primary"):
            go_to("Compare", last)

    options = all_datasets(db)
    data = options[st.selectbox("Dataset", list(options), format_func=lambda h: dataset_label(options[h]))]
    cases = filter_cases(data, "run")
    limit = st.number_input(
        "Cases to use",
        1,
        max(1, len(cases)),
        max(1, len(cases)),
        key=f"limit_{data.dataset_hash}_{len(cases)}",
        help="Uses the first cases in the filtered list",
    )
    cases = cases[:limit]

    modes = ["Offline demo"] if config.public_demo() else ["Offline demo", "Live AI"]
    mode = st.segmented_control("Mode", modes, default="Offline demo", required=True)
    if config.public_demo():
        st.caption("Live AI is turned off in the public demo. To use it, run the app on your own computer; see the README.")
    if mode == "Live AI":
        choices = live_models()
    else:
        st.warning(reports.SIMULATED_NOTE, icon="🧪")
        choices = OFFLINE_IDS
    models = st.multiselect(
        "Models", choices, default=choices[:2], format_func=label, max_selections=config.MAX_MODELS, key=f"models_{mode}"
    )

    a, b, c, d = st.columns(4)
    trials = a.number_input("Trials per case", 1, config.MAX_TRIALS, 1)
    temperature = b.number_input(
        "Temperature", 0.0, 2.0, 0.0, 0.1, help="0 is the most repeatable. The offline baselines ignore this."
    )
    seed = c.number_input("Seed", 0, 2**31 - 10, 42, help="Later trials use the next seed numbers")
    max_out = d.number_input("Max output tokens", 1, config.MAX_OUTPUT_TOKENS, 256)
    a, b, c, d = st.columns(4)
    max_requests = a.number_input("Request limit", 1, config.MAX_REQUESTS, 500)
    max_tokens = b.number_input("Token limit", 1, config.MAX_TOKENS, 500_000, 10_000)
    max_cost = c.number_input("Cost limit (USD, optional)", 0.0, None, None, format="%.4f", placeholder="No limit")
    timeout = d.number_input("Timeout (seconds)", 5, 600, 60)
    try:
        with st.expander("Prices"):
            prices = price_editor(models) if models else {}
        cfg = RunConfig(
            model_ids=models,
            dataset_name=data.name,
            dataset_hash=data.dataset_hash,
            case_ids=[c.case_id for c in cases],
            trials=trials,
            temperature=temperature,
            seed=seed,
            max_output_tokens=max_out,
            timeout_s=timeout,
            prices=prices,
            evaluator_version=EVALUATOR_VERSION,
            budget=Budget(max_requests=max_requests, max_tokens=max_tokens, max_cost_usd=max_cost),
        )
    except ValidationError as exc:
        st.error("Choose at least one model and one case." if not models or not cases else validation_text(exc))
        return
    bound = upper_bounds(cfg, cases, adapters())
    st.markdown(
        f"**{cfg.rows_requested} results planned.** Worst case, if every request is retried: {bound['requests']:,} requests, "
        f"{bound['tokens']:,} tokens, cost {dollars(bound['cost_usd'])}.".replace("$", "\\$")
    )
    over = (
        bound["requests"] > max_requests
        or bound["tokens"] > max_tokens
        or (max_cost is not None and bound["cost_usd"] is not None and bound["cost_usd"] > max_cost)
    )
    if over:
        st.info("The worst case is above a limit. The run may stop early, and partial results will be kept.")
    if st.button("Start experiment", type="primary"):
        try:
            st.session_state.run_id = manager().start(Runner(db, adapters()), cfg, data).run_id
        except (ProviderError, ValueError) as exc:
            st.error(str(exc))
        else:
            st.rerun()


# ---------- Compare ----------


def compare(db: Storage) -> None:
    st.title("Compare models")
    if not (picked := choose_run(db)):
        return
    run, data, outcomes = picked
    run_banner(run, outcomes)
    if not outcomes:
        st.info("This experiment has no results yet.")
        return
    summaries = metrics.summarize(run, data.cases, outcomes)
    st.subheader(metrics.headline(run, outcomes))
    names = {
        "Covered-case accuracy": lambda s: percent(s.covered_accuracy),
        "All-attempt success": lambda s: percent(s.all_attempt_success),
        "Scored / planned": lambda s: f"{s.scored} / {s.requested} ({percent(s.coverage)})",
        "Valid JSON": lambda s: f"{s.json_valid} / {s.json_replies}",
        "Latency p50": lambda s: milliseconds(s.latency_p50_ms),
        "Latency p95": lambda s: milliseconds(s.latency_p95_ms),
        "Total cost": lambda s: dollars(s.cost_usd).replace("$", "\\$"),
    }
    st.table(pd.DataFrame({label(s.model_id): [show(s) for show in names.values()] for s in summaries}, index=list(names)))
    st.caption(
        "Covered-case accuracy ignores failed requests; all-attempt success counts them against the model. "
        "Total cost is unknown when any request did not report usage. Valid JSON describes structure, not correctness."
        + (" Latency, tokens and prices are simulated." if run.simulated else "")
    )

    st.subheader("Accuracy by category")
    st.plotly_chart(
        charts.category_bars(summaries), theme=None, config={"displayModeBar": False}, alt="Accuracy by category for each model"
    )

    left, right = st.columns(2)
    with left:
        st.subheader("Quality and cost")
        points = [
            (i, s.model_id, s.known_cost_usd / (s.attempted - s.unknown_cost_count) * 1000, s.covered_accuracy)
            for i, s in enumerate(summaries)
            if s.attempted > s.unknown_cost_count and s.covered_accuracy is not None
        ]
        if points:
            st.plotly_chart(
                charts.tradeoff(points, "Cost per 1,000 replies (USD)", ".3f"),
                theme=None,
                config={"displayModeBar": False},
                alt="Accuracy against cost per thousand replies",
            )
            if all(p[2] == 0 for p in points):
                st.caption(
                    "Local models have no API fee, so cost does not separate them. Electricity and hardware are not included."
                )
        else:
            st.info("Cost is unknown because no prices were configured.")
    with right:
        st.subheader("Quality and speed")
        points = [
            (i, s.model_id, s.latency_p50_ms, s.covered_accuracy)
            for i, s in enumerate(summaries)
            if s.latency_p50_ms is not None and s.covered_accuracy is not None
        ]
        if points:
            st.plotly_chart(
                charts.tradeoff(points, "Median time to reply (ms)", ",.0f"),
                theme=None,
                config={"displayModeBar": False},
                alt="Accuracy against median time to reply",
            )
    st.subheader("Latency distribution")
    if any(o.latency_ms is not None for o in outcomes):
        st.plotly_chart(
            charts.latency_curve(outcomes, run.config.model_ids),
            theme=None,
            config={"displayModeBar": False},
            alt="Share of replies finished within a given time",
        )
    st.subheader("Result counts")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Model": label(s.model_id),
                    **{STATUS_TEXT[Status(k)]: v for k, v in s.status_counts.items()},
                    "Never attempted": s.requested - s.attempted,
                }
                for s in summaries
            ]
        ),
        hide_index=True,
    )

    if len(run.config.model_ids) > 1:
        st.subheader("Paired statistics")
        pairs = metrics.all_comparisons(run, outcomes)
        for p in pairs:
            st.markdown(f"**{label(p.model_b)} minus {label(p.model_a)}**")
            if p.difference is None:
                st.info(p.note)
                continue
            rows = {
                "Accuracy difference": f"{p.difference * 100:+.1f} points",
                "95% interval": f"{p.ci_low * 100:+.1f} to {p.ci_high * 100:+.1f} points",
                "Shared cases (excluded)": f"{p.pairs} ({p.excluded})",
            }
            if p.mcnemar_p is not None:
                rows[f"Only {label(p.model_a)} correct"] = f"{p.only_a_correct} cases"
                rows[f"Only {label(p.model_b)} correct"] = f"{p.only_b_correct} cases"
            rows["McNemar exact p"] = f"{p.mcnemar_p:.2g}" if p.mcnemar_p is not None else p.mcnemar_note
            st.table(pd.DataFrame({"Result": rows.values()}, index=list(rows)))
        st.caption(
            f"The interval resamples cases {metrics.BOOTSTRAP_REPLICATES:,} times with a fixed seed. Excluded cases lack a "
            "scored reply from both models."
            + (" With several comparisons, treat all of them as exploratory." if len(pairs) > 1 else "")
        )
    if st.button("Inspect failures"):
        go_to("Failure explorer", run.run_id)


# ---------- Failure explorer ----------


def outcome_card(o: Outcome | None, model_id: str) -> None:
    st.markdown(f"**{label(model_id)}**")
    if o is None:
        st.info("Never attempted")
        return
    st.write(STATUS_TEXT[o.status])
    st.caption(o.evaluator_reason or o.provider_error or "")
    st.write("Raw reply")
    st.code(o.response if o.response else "(empty reply)" if o.response == "" else "(no reply)", language=None, wrap_lines=True)
    st.write("Parsed value")
    st.code(
        json.dumps(o.parsed_value, ensure_ascii=False, indent=2) if o.parsed_value is not None else "(could not be parsed)",
        language="json",
    )

    def known(value: object) -> str:
        return "unknown" if value is None else str(value)

    kind = " (simulated)" if o.simulated else ""
    st.caption(
        f"Time {milliseconds(o.latency_ms)}{kind} · input tokens {known(o.input_tokens)} · output tokens {known(o.output_tokens)} · "
        f"attempts {o.attempts} · stop reason {known(o.finish_reason)}"
    )


def failure_explorer(db: Storage) -> None:
    st.title("Failure explorer")
    if not (picked := choose_run(db)):
        return
    run, data, outcomes = picked
    run_banner(run, outcomes)
    by_case = {c.case_id: c for c in data.cases}
    left, middle, right = st.columns(3)
    present = [s for s in Status if any(o.status == s for o in outcomes)]
    statuses = left.multiselect(
        "Result", present, default=[s for s in present if s != Status.CORRECT], format_func=lambda s: STATUS_TEXT[s]
    )
    models = middle.multiselect("Model", run.config.model_ids, default=run.config.model_ids, format_func=label)
    categories = right.multiselect(
        "Category",
        sorted({by_case[c].category.value for c in run.config.case_ids}),
        format_func=lambda k: CATEGORY_NAMES[k],
        placeholder="All categories",
    )
    rows = [
        o
        for o in outcomes
        if o.status in statuses and o.model_id in models and (not categories or by_case[o.case_id].category in categories)
    ]
    st.caption(f"{len(rows)} of {len(outcomes)} results match")
    if not rows:
        st.info("Nothing matches these filters.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Case": o.case_id,
                    "Model": label(o.model_id),
                    "Trial": o.trial_index + 1,
                    "Result": STATUS_TEXT[o.status],
                    "Reason": o.evaluator_reason or o.provider_error,
                    "Reply": o.response,
                }
                for o in rows
            ]
        ),
        hide_index=True,
        height=240,
    )
    keys = list(dict.fromkeys((o.case_id, o.trial_index) for o in rows))
    case_id, trial = st.selectbox(
        "Inspect", keys, format_func=lambda k: k[0] + (f" · trial {k[1] + 1}" if run.config.trials > 1 else "")
    )
    case = by_case[case_id]
    st.write("Prompt")
    st.code(case.input, language=None, wrap_lines=True)
    st.write("Expected answer")
    st.code(json.dumps(case.expected, ensure_ascii=False, indent=2), language="json")
    lookup = {(o.model_id, o.case_id, o.trial_index): o for o in outcomes}
    for column, model_id in zip(st.columns(len(run.config.model_ids), border=True), run.config.model_ids, strict=True):
        with column:
            outcome_card(lookup.get((model_id, case_id, trial)), model_id)


# ---------- Export ----------


def export(db: Storage) -> None:
    st.title("Export")
    if not (picked := choose_run(db)):
        return
    run, data, outcomes = picked
    run_banner(run, outcomes)
    if run.status == RunStatus.RUNNING:
        st.info("Exports are available when the experiment finishes.")
        return
    report = reports.markdown_report(run, data, outcomes)
    files: list[tuple[str, str, Callable[[], str], str, str]] = [
        ("Report", "report.md", lambda: report, "text/markdown", "Methods, results and caveats"),
        ("Results", "outcomes.csv", lambda: reports.outcomes_csv(outcomes), "text/csv", "One row per model reply"),
        (
            "Manifest",
            "manifest.json",
            lambda: reports.manifest_json(run, data, outcomes),
            "application/json",
            "Settings, versions and counts",
        ),
        (
            "Full bundle",
            "bundle.json",
            lambda: reports.bundle_json(run, data, outcomes),
            "application/json",
            "Reopens in this app from data/saved_runs",
        ),
    ]
    for column, (title, name, make, mime, about) in zip(st.columns(4), files, strict=True):
        column.download_button(
            f"{title} ({Path(name).suffix[1:].upper()})", make(), f"{run.run_id}-{name}", mime, width="stretch"
        )
        column.caption(about)
    st.caption(
        "In the CSV, replies that look like spreadsheet formulas start with an apostrophe. The bundle keeps the exact text."
    )
    with st.container(border=True):
        st.markdown(report.replace("$", "\\$"))


PAGES: dict[str, Callable[[Storage], None]] = {
    "Overview": overview,
    "Dataset builder": dataset_builder,
    "Run experiment": run_experiment,
    "Compare": compare,
    "Failure explorer": failure_explorer,
    "Export": export,
}
