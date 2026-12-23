import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from src import config
from src.core import metrics, reports
from src.core.runners import Runner, upper_bounds
from src.providers import OFFLINE_IDS
from src.providers.offline import OfflineAdapter
from src.schemas import RunStatus
from src.storage import Storage
from tests.helpers import config_for, load_fixture

TIMING = {"run_id", "latency_ms"}


def offline_run(path):
    data, storage = load_fixture(), Storage(path)
    runner = Runner(storage, {"offline": OfflineAdapter()})
    run = runner.start(config_for(data, OFFLINE_IDS), data)
    assert storage.get_run(run.run_id).status is RunStatus.RUNNING and not storage.outcomes(run.run_id)
    run = runner.execute(run, data)
    return run, data, storage.outcomes(run.run_id), storage


def test_full_offline_workflow_is_repeatable(tmp_path):
    run, data, first, storage = offline_run(tmp_path / "a.sqlite3")
    _, _, second, _ = offline_run(tmp_path / "b.sqlite3")
    assert run.status is RunStatus.COMPLETED and run.simulated and len(first) == 144
    assert [o.model_dump(exclude=TIMING) for o in first] == [o.model_dump(exclude=TIMING) for o in second]
    ids = [{o.case_id for o in first if o.model_id == m} for m in OFFLINE_IDS]
    assert ids[0] == ids[1]
    assert metrics.compare(run, first, *OFFLINE_IDS).pairs >= 60
    assert "SIMULATED" in reports.markdown_report(run, data, first)

    (tmp_path / "saved").mkdir()
    (tmp_path / "saved" / "run.json").write_text(reports.bundle_json(run, data, first))
    (tmp_path / "saved" / "bad.json").write_text("{}")
    fresh = Storage(tmp_path / "c.sqlite3")
    for _ in range(2):
        assert reports.import_saved_runs(fresh, tmp_path / "saved") == ["bad.json: Not a readable saved run"]
    assert fresh.outcomes(run.run_id) == first and fresh.get_run(run.run_id).recorded


def test_actual_usage_stays_under_the_estimate(tmp_path):
    run, data, outcomes, _ = offline_run(tmp_path / "a.sqlite3")
    bound = upper_bounds(run.config, data.cases, {"offline": OfflineAdapter()})
    assert sum((o.input_tokens or 0) + (o.output_tokens or 0) for o in outcomes) < bound["tokens"]
    assert bound["cost_usd"] is None  # no prices were configured


def cli(folder, *args):
    command = [sys.executable, "scripts/evaluate.py", "--db", str(folder / "x.sqlite3"), "--out", str(folder / "out")]
    return subprocess.run([*command, *args], cwd=config.ROOT, capture_output=True, text=True, timeout=120)


def test_command_line_run_and_refusals(tmp_path):
    cases = [("ok", "--limit", "12"), ("live", "--models", "ollama/qwen2.5:7b"), ("budget", "--max-requests", "5")]
    with ThreadPoolExecutor(3) as pool:  # separate processes and databases, so they can overlap
        done, live, budget = pool.map(lambda c: cli(tmp_path / c[0], *c[1:]), cases)
    assert done.returncode == 0 and "SIMULATED" in done.stdout, done.stderr
    assert len(list((tmp_path / "ok" / "out").glob("*/*"))) == 4
    assert live.returncode == 2 and budget.returncode == 1
