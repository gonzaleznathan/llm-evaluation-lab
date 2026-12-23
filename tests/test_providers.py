import json
import sqlite3

import httpx
import pytest
from pydantic import ValidationError

from src.core.budget import BudgetExceeded, BudgetTracker, cost_usd, load_prices
from src.core.datasets import load_fixture
from src.core.evaluators import evaluate
from src.providers.base import ModelRequest, ProviderError, ProviderTimeout, max_input_tokens
from src.providers.offline import OfflineAdapter
from src.providers.ollama import CONTEXT_TOKENS, OllamaAdapter
from src.schemas import Budget, Outcome, Price, Run, RunConfig, RunStatus, Status
from src.storage import Storage

REQ = ModelRequest("hello", 20, 0.0, 7, 5)
PRICE = Price(input_per_million=1, output_per_million=2, source="test", as_of="2026-01-01")


def ollama(handler):
    return OllamaAdapter("http://127.0.0.1:11434", ["m:1b"], httpx.MockTransport(handler))


def run_config(**extra):
    base = dict(model_ids=["offline/rules-full"], dataset_name="d", dataset_hash=load_fixture().dataset_hash,
                case_ids=["num-001"], budget=Budget(max_requests=5, max_tokens=5000), evaluator_version="1")
    return RunConfig(**(base | extra))


def test_offline_baselines_are_deterministic_and_imperfect():
    adapter, cases = OfflineAdapter(), load_fixture().cases
    totals = {}
    for model in ("rules-full", "rules-naive"):
        statuses = []
        for case in cases:
            request = ModelRequest(case.input, 256, 0, 1, 5)
            try:
                first = adapter.generate(model, request)
            except ProviderTimeout:
                statuses.append(Status.TIMEOUT)
                continue
            assert first == adapter.generate(model, request) and first.simulated
            statuses.append(evaluate(case, first.text).status)
        totals[model] = statuses
    full, naive = (totals[m].count(Status.CORRECT) for m in ("rules-full", "rules-naive"))
    assert len(cases) > full > naive > 0
    assert {Status.WRONG, Status.INVALID, Status.TIMEOUT} <= set(totals["rules-naive"])


def test_offline_baseline_admits_unknown_prompts():
    assert OfflineAdapter().generate("rules-full", REQ).text == "UNKNOWN"


def test_ollama_request_and_response_mapping():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content), path=request.url.path)
        return httpx.Response(200, json={"message": {"content": "hi"}, "prompt_eval_count": 9, "eval_count": 2,
                                         "done_reason": "stop"})

    reply = ollama(handler).generate("m:1b", REQ)
    assert (reply.text, reply.input_tokens, reply.output_tokens, reply.finish_reason) == ("hi", 9, 2, "stop")
    assert not reply.simulated and reply.latency_ms >= 0
    assert seen["path"] == "/api/chat" and seen["stream"] is False
    assert seen["options"] == {"temperature": 0.0, "seed": 7, "num_predict": 20, "num_ctx": CONTEXT_TOKENS}


def test_ollama_missing_usage_stays_unknown():
    reply = ollama(lambda r: httpx.Response(200, json={"message": {"content": "hi"}})).generate("m:1b", REQ)
    assert reply.input_tokens is None and reply.output_tokens is None


def _raise(exc):
    def handler(request):
        raise exc
    return handler


@pytest.mark.parametrize("handler,kind,retryable", [
    (_raise(httpx.ReadTimeout("secret-detail")), ProviderTimeout, False),
    (_raise(httpx.ConnectError("secret-detail")), ProviderError, True),
    (_raise(httpx.RemoteProtocolError("secret-detail")), ProviderError, False),
    (lambda r: httpx.Response(500, text="secret-detail"), ProviderError, False),
    (lambda r: httpx.Response(404, text="secret-detail"), ProviderError, False),
    (lambda r: httpx.Response(200, text="secret-detail"), ProviderError, False),
    (lambda r: httpx.Response(200, json=[]), ProviderError, False),
    (lambda r: httpx.Response(200, json={"message": None}), ProviderError, False),
])
def test_ollama_failures_are_typed_and_sanitized(handler, kind, retryable):
    with pytest.raises(ProviderError) as info:
        ollama(handler).generate("m:1b", REQ)
    assert type(info.value) is kind and info.value.retryable is retryable
    assert "secret-detail" not in str(info.value)


def test_ollama_only_uses_configured_and_installed_models():
    adapter = ollama(lambda r: httpx.Response(200, json={"models": [{"name": "other:1b"}]}))
    assert adapter.available() == []
    with pytest.raises(ProviderError, match="not installed"):
        adapter.describe("m:1b")
    with pytest.raises(ProviderError, match="LAB_OLLAMA_MODELS"):
        adapter.generate("other:1b", REQ)


@pytest.mark.parametrize("url", ["http://example.com:11434", "https://127.0.0.1", "http://u:p@127.0.0.1", "file:///x",
                                 "http://127.0.0.1.example.com", "http://192.168.1.5:11434"])
def test_ollama_address_must_be_local(url):
    with pytest.raises(ValueError, match="this computer"):
        OllamaAdapter(url, [])


def test_cost_formula_and_unknowns():
    assert cost_usd(1_000_000, 500_000, PRICE) == 2.0
    assert cost_usd(10, 10, None) is None and cost_usd(None, 10, PRICE) is None
    assert set(load_prices()) >= {"offline/rules-full", "ollama/qwen2.5:7b"}


def test_budget_reserves_worst_case_then_settles():
    tracker = BudgetTracker(Budget(max_requests=3, max_tokens=250))
    held = tracker.reserve(50, 50, None)
    tracker.settle(held, 10, 5, None)
    assert (tracker.requests, tracker.tokens) == (1, 15)
    tracker.settle(tracker.reserve(50, 50, None), None, None, None)  # failed call keeps its reservation
    assert tracker.tokens == 115
    with pytest.raises(BudgetExceeded, match="tokens"):
        tracker.reserve(100, 50, None)
    tracker.reserve(1, 1, None)
    with pytest.raises(BudgetExceeded, match="Request limit"):
        tracker.reserve(1, 1, None)


def test_cost_budget_needs_prices_and_is_enforced():
    with pytest.raises(ValidationError, match="without prices"):
        run_config(budget=Budget(max_requests=1, max_tokens=1, max_cost_usd=1))
    tracker = BudgetTracker(Budget(max_requests=9, max_tokens=5_000_000, max_cost_usd=1.5))
    tracker.reserve(1_000_000, 0, PRICE)
    with pytest.raises(BudgetExceeded, match="cost limit"):
        tracker.reserve(1_000_000, 0, PRICE)


def test_input_bound_covers_multibyte_text():
    assert max_input_tokens("é" * 100) > 200


def test_storage_round_trip_dedup_interrupt_and_clear(tmp_path):
    db, data = Storage(tmp_path / "a" / "lab.sqlite3"), load_fixture()
    db.save_dataset(data)
    db.save_dataset(data)
    run = Run(run_id="r1", config=run_config(), status=RunStatus.RUNNING, started_at="2026-01-01T00:00:00+00:00")
    db.create_run(run)
    outcome = Outcome(run_id="r1", case_id="num-001", model_id="m", trial_index=0, status=Status.WRONG, passed=False,
                      response="'); DROP TABLE runs;--", parsed_value={"a": [1, None]})
    db.add_outcome(outcome)
    with pytest.raises(sqlite3.IntegrityError):
        db.add_outcome(outcome)
    assert db.outcomes("r1") == [outcome] and db.get_run("r1") == run
    assert db.outcome_counts("r1") == {"wrong": 1}
    assert db.mark_interrupted() == 1 and db.get_run("r1").status is RunStatus.INTERRUPTED
    db.clear_user_data()
    assert db.list_runs() == [] and db.get_dataset(data.dataset_hash) is None


def test_frozen_config_cannot_be_changed():
    with pytest.raises(ValidationError):
        run_config().trials = 3
