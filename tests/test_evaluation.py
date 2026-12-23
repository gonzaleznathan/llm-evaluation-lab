import csv
import io
import json
import threading
from collections import Counter
from enum import StrEnum

import numpy as np
import pytest

from src import config
from src.core import metrics, reports
from src.providers.base import ProviderError, ProviderTimeout
from src.schemas import Budget, RunStatus, Status
from src.storage import Storage
from tests.helpers import load_fixture, run_fake


def by_model(run, data, outcomes):
    return {s.model_id: s for s in metrics.summarize(run, data.cases, outcomes)}


def fail(exc):
    raise exc


def test_failures_stay_visible_without_fake_usage(tmp_path):
    def reply(model, prompt, _):
        if model == "a" and prompt.endswith(" 3"):
            fail(ProviderTimeout("slow"))
        if model == "a" and prompt.endswith(" 4"):
            fail(ProviderError("broken"))
        return "yes"
    run, data, outcomes, _ = run_fake(tmp_path, reply)
    a = by_model(run, data, outcomes)["fake/a"]
    assert (a.attempted, a.scored, a.correct) == (12, 10, 10)
    assert a.covered_accuracy == 1.0 and a.all_attempt_success == pytest.approx(10 / 12)
    assert a.coverage == pytest.approx(10 / 12) and run.status is RunStatus.COMPLETED
    failed = [o for o in outcomes if o.passed is None]
    assert {o.status for o in failed} == {Status.TIMEOUT, Status.PROVIDER_ERROR}
    assert all(o.input_tokens is o.output_tokens is o.cost_usd is o.latency_ms is None for o in failed)


def test_retry_happens_once_and_only_for_retryable_errors(tmp_path):
    def reply(model, prompt, call):
        return fail(ProviderError("down", retryable=True)) if call == 1 else "yes"
    run, _, outcomes, adapter = run_fake(tmp_path, reply, ["fake/a"])
    assert len(adapter.calls) == 13 and outcomes[0].attempts == 2 and outcomes[0].passed


def test_circuit_breaker_stops_a_dead_model_but_not_the_other(tmp_path):
    run, data, outcomes, _ = run_fake(tmp_path, lambda m, p, n: fail(ProviderTimeout("x")) if m == "a" else "yes")
    s = by_model(run, data, outcomes)
    assert run.status is RunStatus.FAILED and "5 failed requests" in run.note
    assert (s["fake/a"].attempted, s["fake/a"].requested, s["fake/b"].correct) == (5, 12, 12)
    assert s["fake/a"].covered_accuracy is None


@pytest.mark.parametrize("budget", [
    Budget(max_requests=5, max_tokens=1_000_000), Budget(max_requests=1000, max_tokens=440),
])
def test_budget_stops_further_calls(tmp_path, budget):
    run, _, outcomes, adapter = run_fake(tmp_path, lambda *_: "yes", budget=budget, max_output_tokens=200)
    assert run.status is RunStatus.BUDGET_STOPPED and "limit" in run.note
    assert 0 < len(outcomes) == len(adapter.calls) < 24


def test_retry_blocked_by_budget_keeps_the_failure(tmp_path):
    run, _, outcomes, _ = run_fake(tmp_path, lambda *_: fail(ProviderError("down", retryable=True)), ["fake/a"],
                                   budget=Budget(max_requests=1, max_tokens=100_000))
    assert [o.status for o in outcomes] == [Status.PROVIDER_ERROR] and run.status is RunStatus.BUDGET_STOPPED


def test_cancel_between_calls_keeps_partial_results(tmp_path):
    cancel = threading.Event()
    run, data, outcomes, adapter = run_fake(tmp_path, lambda *_: "yes", cancel=cancel,
                                            progress=lambda n, _: cancel.set() if n == 3 else None)
    assert run.status is RunStatus.CANCELLED and len(outcomes) == len(adapter.calls) == 3
    assert "Incomplete run" in reports.markdown_report(run, data, outcomes)


def test_warmup_uses_budget_but_is_not_scored(tmp_path):
    run, _, outcomes, adapter = run_fake(tmp_path, lambda *_: "yes", ["fake/a"], warmup=True,
                                         budget=Budget(max_requests=5, max_tokens=100_000))
    assert len(adapter.calls) == 5 and len(outcomes) == 4 and adapter.released == ["a"]


def test_missing_model_is_refused_before_any_call(tmp_path):
    with pytest.raises(ProviderError, match="not installed"):
        run_fake(tmp_path, lambda *_: "yes", ["fake/missing"])


def test_unexpected_adapter_bug_is_recorded_not_leaked(tmp_path):
    _, _, outcomes, _ = run_fake(tmp_path, lambda *_: fail(RuntimeError("secret")), ["fake/a"])
    assert outcomes[0].status is Status.PROVIDER_ERROR and "secret" not in outcomes[0].provider_error


def test_trials_are_averaged_within_case_and_hide_mcnemar(tmp_path):
    seeds = []

    def reply(model, prompt, call):
        return "yes" if model == "b" or call % 2 else "no"
    run, data, outcomes, adapter = run_fake(tmp_path, reply, trials=2)
    seeds = {r.seed for _, r in adapter.calls}
    assert len(seeds) == 2
    result = metrics.compare(run, outcomes, "fake/a", "fake/b")
    assert result.pairs == 12 and result.difference == pytest.approx(0.5)
    assert result.mcnemar_p is None and "exactly one result" in result.mcnemar_note


def test_identical_scores_give_zero_difference_and_width(tmp_path):
    run, _, outcomes, _ = run_fake(tmp_path, lambda m, p, _: "no" if p.endswith("1") else "yes")
    r = metrics.compare(run, outcomes, "fake/a", "fake/b")
    assert (r.difference, r.ci_low, r.ci_high, r.mcnemar_p) == (0, 0, 0, 1.0)
    assert "No clear accuracy difference" in metrics.headline(run, outcomes)


def test_mcnemar_and_direction_against_hand_calculation(tmp_path):
    # Model a misses 6 cases that b gets right; b misses none: p = 2 * 0.5**6.
    run, _, outcomes, _ = run_fake(tmp_path, lambda m, p, _: "no" if m == "a" and int(p.split()[1]) < 6 else "yes")
    r = metrics.compare(run, outcomes, "fake/a", "fake/b")
    assert (r.only_a_correct, r.only_b_correct) == (0, 6) and r.mcnemar_p == pytest.approx(0.03125)
    assert r.difference == 0.5 and 0 < r.ci_low < 0.5 < r.ci_high
    assert metrics.headline(run, outcomes).startswith("fake/b was 50.0 percentage points more accurate than fake/a")
    back = metrics.compare(run, outcomes, "fake/b", "fake/a")
    assert back.difference == -0.5


@pytest.mark.parametrize("a,b,p", [(0, 0, 1.0), (3, 3, 1.0), (1, 9, 0.021484375), (9, 1, 0.021484375), (0, 5, 0.0625)])
def test_mcnemar_known_values(a, b, p):
    assert metrics.mcnemar_exact(a, b) == pytest.approx(p)


def test_bootstrap_is_deterministic():
    d = np.random.default_rng(0).normal(size=50)
    assert metrics.bootstrap_ci(d) == metrics.bootstrap_ci(d) != metrics.bootstrap_ci(d, seed=9)
    with pytest.raises(ValueError):
        metrics.bootstrap_ci(d, replicates=10)


def test_too_few_pairs_is_not_available(tmp_path):
    run, _, outcomes, _ = run_fake(tmp_path, lambda m, p, n: "yes", budget=Budget(max_requests=12, max_tokens=100_000))
    r = metrics.compare(run, outcomes, "fake/a", "fake/b")
    assert r.pairs == 0 and r.difference is None and r.note.startswith("Not available")
    assert "Not available" in metrics.headline(run, outcomes)


def test_exports_reproduce_counts_and_reopen(tmp_path):
    def reply(model, prompt, _):
        return fail(ProviderTimeout("slow")) if prompt.endswith(" 2") else "=1+1" if prompt.endswith(" 5") else "yes"
    run, data, outcomes, _ = run_fake(tmp_path, reply)
    paths = reports.write_exports(tmp_path / "out", run, data, outcomes)
    rows = list(csv.DictReader(io.StringIO(paths["outcomes.csv"].read_text())))
    body = json.loads(paths["manifest.json"].read_text())
    assert len(rows) == body["rows_completed"] == body["rows_requested"] == 24
    for s in body["summary"]:
        mine = [r for r in rows if r["model_id"] == s["model_id"]]
        assert Counter(r["status"] for r in mine) == body["status_counts"][s["model_id"]]
        assert sum(r["passed"] == "True" for r in mine) == s["correct"] == 10
        assert sum(r["passed"] != "" for r in mine) == s["scored"] == 11
    assert "'=1+1" in {r["response"] for r in rows}
    again, data2, outcomes2 = reports.load_bundle(paths["bundle.json"].read_text())
    assert outcomes2 == outcomes and again.config == run.config and again.recorded
    text = paths["report.md"].read_text()
    assert "## Methods" in text and "## Caveats" in text


def test_tampered_bundle_is_rejected(tmp_path):
    run, data, outcomes, _ = run_fake(tmp_path, lambda *_: "yes")
    body = json.loads(reports.bundle_json(run, data, outcomes))
    body["dataset"]["cases"][0]["expected"] = "no"
    with pytest.raises(ValueError, match="hash"):
        reports.load_bundle(json.dumps(body))
    body = json.loads(reports.bundle_json(run, data, outcomes))
    body["outcomes"].append(body["outcomes"][0])
    with pytest.raises(ValueError, match="outcomes"):
        reports.load_bundle(json.dumps(body))


def test_summary_survives_a_module_reload(tmp_path):
    """Streamlit can reload modules mid-session, leaving two copies of each enum. Counts must not change."""
    run, data, outcomes, _ = run_fake(tmp_path, lambda *_: "yes")
    before = metrics.summarize(run, data.cases, outcomes)
    twin = StrEnum("Status", {s.name: s.value for s in Status})
    stale = [o.model_copy(update={"status": twin(o.status.value)}) for o in outcomes]
    assert metrics.summarize(run, data.cases, stale) == before and before[0].correct == 12


def test_headline_admits_when_the_two_methods_disagree(tmp_path):
    # Five one-sided wins: the interval excludes zero, but the exact p is 0.0625.
    run, _, outcomes, _ = run_fake(tmp_path, lambda m, p, _: "no" if m == "a" and int(p.split()[1]) < 5 else "yes")
    assert metrics.compare(run, outcomes, "fake/a", "fake/b").ci_low > 0
    assert "borderline: an exact test gives p = 0.062" in metrics.headline(run, outcomes)


def test_shipped_benchmark_opens_and_matches_the_docs(tmp_path):
    storage = Storage(tmp_path / "s.sqlite3")
    assert reports.import_saved_runs(storage) == []
    run = next(r for r in storage.list_runs() if not r.simulated)
    data, outcomes = storage.get_dataset(run.config.dataset_hash), storage.outcomes(run.run_id)
    assert data.dataset_hash == load_fixture().dataset_hash and len(outcomes) == run.config.rows_requested
    for page in ("README.md", "docs/case_study.md"):
        text = (config.ROOT / page).read_text()
        for s in metrics.summarize(run, data.cases, outcomes):
            assert f"{s.correct} / {s.attempted}" in text and reports.percent(s.covered_accuracy) in text
    assert reports.markdown_report(run, data, outcomes) == (config.ROOT / "docs/benchmark/report.md").read_text()
