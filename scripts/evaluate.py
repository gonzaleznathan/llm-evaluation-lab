"""Run an experiment from the command line and export the results.

Offline demo:  python scripts/evaluate.py
Real models:   python scripts/evaluate.py --live
"""

import argparse
import signal
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402
from src.core import datasets  # noqa: E402
from src.core.budget import load_prices  # noqa: E402
from src.core.evaluators import EVALUATOR_VERSION  # noqa: E402
from src.core.metrics import headline, summarize  # noqa: E402
from src.core.reports import SIMULATED_NOTE, dollars, milliseconds, percent, write_exports  # noqa: E402
from src.core.runners import Runner  # noqa: E402
from src.providers import OFFLINE_IDS, ProviderError, default_adapters  # noqa: E402
from src.schemas import Budget, RunConfig, RunStatus  # noqa: E402
from src.storage import Storage  # noqa: E402


def spread(cases, limit):
    """Take a small sample evenly across categories and difficulties, without randomness."""
    groups = {}
    for case in cases:
        groups.setdefault((case.difficulty, case.category), []).append(case)
    queues, picked = [groups[k] for k in sorted(groups, key=str)], []
    while len(picked) < min(limit, len(cases)):
        for queue in queues:
            if queue and len(picked) < limit:
                picked.append(queue.pop(0))
    return picked


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="use the configured Ollama models")
    parser.add_argument("--models", help="comma-separated model IDs, e.g. ollama/qwen2.5:7b")
    parser.add_argument("--dataset", type=Path, help="a .jsonl or .csv file; default is the curated suite")
    parser.add_argument("--limit", type=int, help="use only this many cases, spread across categories")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-output-tokens", type=int, default=256)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--max-requests", type=int, default=500)
    parser.add_argument("--max-tokens", type=int, default=500_000)
    parser.add_argument("--max-cost", type=float)
    parser.add_argument("--db", type=Path, default=config.db_path())
    parser.add_argument("--out", type=Path, default=config.ROOT / "var" / "exports")
    args = parser.parse_args()

    defaults = [f"ollama/{m}" for m in config.ollama_models()] if args.live else OFFLINE_IDS
    models = [m.strip() for m in args.models.split(",")] if args.models else defaults
    if not args.live and any(not m.startswith("offline/") for m in models):
        parser.error("real models need --live")
    try:
        data = datasets.parse_upload(args.dataset.name, args.dataset.read_bytes()) if args.dataset else datasets.load_fixture()
        cases = spread(data.cases, args.limit) if args.limit else data.cases
        cfg = RunConfig(
            model_ids=models, dataset_name=data.name, dataset_hash=data.dataset_hash, case_ids=[c.case_id for c in cases],
            trials=args.trials, temperature=args.temperature, seed=args.seed, max_output_tokens=args.max_output_tokens,
            timeout_s=args.timeout, prices={k: v for k, v in load_prices().items() if k in models},
            budget=Budget(max_requests=args.max_requests, max_tokens=args.max_tokens, max_cost_usd=args.max_cost),
            evaluator_version=EVALUATOR_VERSION)
        storage = Storage(args.db)
        runner = Runner(storage, default_adapters())
        run = runner.start(cfg, data)
    except (ValueError, OSError, ProviderError) as exc:
        print(f"Could not start: {exc}", file=sys.stderr)
        return 2

    cancel = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: cancel.set())
    print(f"{run.run_id}: {cfg.rows_requested} results planned. Press Ctrl+C to stop after the current request.")
    step = max(1, cfg.rows_requested // 12)
    run = runner.execute(run, data, cancel, lambda n, total: print(f"  {n}/{total}", flush=True) if n % step == 0 else None)

    outcomes = storage.outcomes(run.run_id)
    if run.simulated:
        print(SIMULATED_NOTE)
    print(f"Status: {run.status.value}" + (f" ({run.note})" if run.note else ""))
    for s in summarize(run, data.cases, outcomes):
        print(f"  {s.model_id}: {s.correct}/{s.attempted} correct, covered accuracy {percent(s.covered_accuracy)}, "
              f"p50 {milliseconds(s.latency_p50_ms)}, cost {dollars(s.cost_usd)}")
    print(headline(run, outcomes))
    for path in write_exports(args.out / run.run_id, run, data, outcomes).values():
        print(f"  wrote {path}")
    return 0 if run.status is RunStatus.COMPLETED else 1


if __name__ == "__main__":
    sys.exit(main())
