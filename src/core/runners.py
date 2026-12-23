"""Executes a frozen run configuration, one request at a time, saving each outcome as it arrives."""

from __future__ import annotations

import platform
import subprocess
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from os import getpid
from typing import Any

from src.core.budget import BudgetExceeded, BudgetTracker, cost_usd
from src.core.evaluators import EVALUATOR_VERSION, evaluate
from src.providers import split_id
from src.providers.base import Adapter, ModelRequest, ProviderError, ProviderTimeout, max_input_tokens
from src.schemas import Case, Dataset, Outcome, Run, RunConfig, RunStatus, Status
from src.storage import Storage

MAX_CONSECUTIVE_FAILURES = 5
WARMUP_TIMEOUT_S = 180
WARMUP_PROMPT = "Reply with only the word READY."

Progress = Callable[[int, int], None]


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def environment() -> dict[str, Any]:
    """Hardware and versions only; nothing that identifies the owner."""
    info: dict[str, Any] = {"system": f"{platform.system()} {platform.release()}", "python": platform.python_version()}
    if platform.system() == "Darwin":
        for key, name in (("chip", "machdep.cpu.brand_string"), ("memory_bytes", "hw.memsize")):
            try:
                out = subprocess.run(["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, timeout=5)
                info[key] = out.stdout.strip() or None
            except (OSError, subprocess.SubprocessError):
                info[key] = None
    return info


def upper_bounds(cfg: RunConfig, cases: list[Case], adapters: dict[str, Adapter]) -> dict[str, float | int | None]:
    """Worst case if every request is retried and every reply is as long as allowed."""
    inputs = sum(max_input_tokens(c.input) for c in cases)
    requests = tokens = 0
    cost: float | None = 0.0
    for model_id in cfg.model_ids:
        sends = cfg.trials * (1 + cfg.max_retries)
        rows, tokens_in, tokens_out = len(cases) * sends, inputs * sends, len(cases) * sends * cfg.max_output_tokens
        adapter = adapters.get(split_id(model_id)[0])
        if adapter and adapter.needs_warmup:
            rows, tokens_in, tokens_out = rows + 1, tokens_in + max_input_tokens(WARMUP_PROMPT), tokens_out + 5
        requests, tokens = requests + rows, tokens + tokens_in + tokens_out
        part = cost_usd(tokens_in, tokens_out, cfg.prices.get(model_id))
        cost = None if cost is None or part is None else cost + part
    return {"requests": requests, "tokens": tokens, "cost_usd": cost}


class Runner:
    def __init__(self, storage: Storage, adapters: dict[str, Adapter]):
        self.storage, self.adapters = storage, adapters

    def _adapter(self, model_id: str) -> tuple[Adapter, str]:
        provider, model = split_id(model_id)
        if provider not in self.adapters:
            raise ProviderError(f"Provider '{provider}' is not available")
        return self.adapters[provider], model

    def start(self, cfg: RunConfig, dataset: Dataset) -> Run:
        """Check everything and save the manifest. No case is sent to a model here."""
        if cfg.dataset_hash != dataset.dataset_hash:
            raise ValueError("The dataset changed after this run was configured")
        if cfg.evaluator_version != EVALUATOR_VERSION:
            raise ValueError("The scoring code changed after this run was configured")
        if unknown := set(cfg.case_ids) - {c.case_id for c in dataset.cases}:
            raise ValueError(f"Unknown case IDs: {', '.join(sorted(unknown)[:5])}")
        details = {}
        for model_id in cfg.model_ids:
            adapter, model = self._adapter(model_id)
            details[model_id] = adapter.describe(model)
        run = Run(run_id=f"run-{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}", config=cfg,
                  status=RunStatus.RUNNING, started_at=now(), environment=environment(), model_details=details,
                  owner_pid=getpid())
        self.storage.save_dataset(dataset)
        self.storage.create_run(run)
        return run

    def execute(self, run: Run, dataset: Dataset, cancel: threading.Event | None = None,
                progress: Progress | None = None) -> Run:
        cancel = cancel or threading.Event()
        cfg, notes, done = run.config, [], 0
        by_id = {c.case_id: c for c in dataset.cases}
        tracker = BudgetTracker(cfg.budget)
        status = RunStatus.COMPLETED
        try:
            for model_id in cfg.model_ids:
                adapter, model = self._adapter(model_id)
                failures = 0
                try:
                    if adapter.needs_warmup and not cancel.is_set():
                        self._warm_up(adapter, model_id, model, cfg, tracker)
                    for trial, case_id in ((t, c) for t in range(cfg.trials) for c in cfg.case_ids):
                        if cancel.is_set():
                            break
                        outcome = self._one(run.run_id, adapter, model_id, model, by_id[case_id], trial, cfg, tracker)
                        self.storage.add_outcome(outcome)
                        done += 1
                        if progress:
                            progress(done, cfg.rows_requested)
                        failed = outcome.status in (Status.TIMEOUT, Status.PROVIDER_ERROR)
                        failures = failures + 1 if failed else 0
                        if failures >= MAX_CONSECUTIVE_FAILURES:
                            status = RunStatus.FAILED
                            notes.append(f"{model_id} was stopped after {failures} failed requests in a row")
                            break
                finally:
                    adapter.release(model)
                if cancel.is_set():
                    break
            if cancel.is_set() and done < cfg.rows_requested:
                status = RunStatus.CANCELLED
                notes.append("Stopped by the user")
        except BudgetExceeded as exc:
            status = RunStatus.BUDGET_STOPPED
            notes.append(str(exc))
        except Exception as exc:
            self._finish(run, RunStatus.FAILED, [*notes, f"Unexpected error ({type(exc).__name__})"])
            raise
        return self._finish(run, status, notes)

    def _finish(self, run: Run, status: RunStatus, notes: list[str]) -> Run:
        final = run.model_copy(update={"status": status, "completed_at": now(), "note": "; ".join(notes) or None})
        self.storage.finish_run(final)
        return final

    def _warm_up(self, adapter: Adapter, model_id: str, model: str, cfg: RunConfig, tracker: BudgetTracker) -> None:
        """Loads the model so that loading time is not counted as answer time. Uses budget; is never scored."""
        price = cfg.prices.get(model_id)
        held = tracker.reserve(max_input_tokens(WARMUP_PROMPT), 5, price)
        request = ModelRequest(WARMUP_PROMPT, 5, cfg.temperature, cfg.seed, max(cfg.timeout_s, WARMUP_TIMEOUT_S))
        try:
            reply = adapter.generate(model, request)
        except ProviderError:
            return  # the scored requests will record the problem
        tracker.settle(held, reply.input_tokens, reply.output_tokens, price)

    def _one(self, run_id: str, adapter: Adapter, model_id: str, model: str, case: Case, trial: int,
             cfg: RunConfig, tracker: BudgetTracker) -> Outcome:
        price = cfg.prices.get(model_id)
        base = {"run_id": run_id, "case_id": case.case_id, "model_id": model_id, "trial_index": trial,
                "simulated": adapter.simulated}
        # Each trial gets its own seed; otherwise repeated trials would be copies.
        request = ModelRequest(case.input, cfg.max_output_tokens, cfg.temperature, cfg.seed + trial, cfg.timeout_s)
        attempts, error = 0, ""
        while True:
            try:
                held = tracker.reserve(max_input_tokens(case.input), cfg.max_output_tokens, price)
            except BudgetExceeded:
                if attempts:  # keep the failure that already happened visible
                    return Outcome(**base, status=Status.PROVIDER_ERROR, attempts=attempts,
                                   provider_error=f"{error}; no budget left to retry")
                raise
            attempts += 1
            try:
                reply = adapter.generate(model, request)
                break
            except ProviderTimeout as exc:
                return Outcome(**base, status=Status.TIMEOUT, attempts=attempts, provider_error=str(exc))
            except ProviderError as exc:
                error = str(exc)
                if exc.retryable and attempts <= cfg.max_retries:
                    continue
                return Outcome(**base, status=Status.PROVIDER_ERROR, attempts=attempts, provider_error=error)
            except Exception as exc:  # an adapter bug must not lose the rest of the run
                return Outcome(**base, status=Status.PROVIDER_ERROR, attempts=attempts,
                               provider_error=f"Unexpected adapter error ({type(exc).__name__})")
        tracker.settle(held, reply.input_tokens, reply.output_tokens, price)
        base |= {"response": reply.text, "latency_ms": reply.latency_ms, "input_tokens": reply.input_tokens,
                 "output_tokens": reply.output_tokens, "finish_reason": reply.finish_reason, "attempts": attempts,
                 "cost_usd": cost_usd(reply.input_tokens, reply.output_tokens, price)}
        try:
            result = evaluate(case, reply.text)
        except Exception as exc:
            return Outcome(**base, status=Status.EVALUATOR_ERROR, evaluator_reason=f"Scoring failed ({type(exc).__name__})")
        return Outcome(**base, status=result.status, parsed_value=result.parsed_value, passed=result.passed,
                       schema_valid=result.schema_valid, evaluator_reason=result.reason)
