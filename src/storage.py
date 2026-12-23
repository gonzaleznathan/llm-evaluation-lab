"""SQLite persistence. Every query is parameterized; each operation uses its own connection."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from src.schemas import Dataset, Outcome, Run, RunStatus

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    dataset_hash TEXT PRIMARY KEY, source TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, dataset_hash TEXT NOT NULL REFERENCES datasets(dataset_hash),
    status TEXT NOT NULL, started_at TEXT NOT NULL, owner_pid INTEGER, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outcomes (
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    model_id TEXT NOT NULL, case_id TEXT NOT NULL, trial_index INTEGER NOT NULL,
    status TEXT NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY (run_id, model_id, case_id, trial_index)
);
"""


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class Storage:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=15)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def save_dataset(self, dataset: Dataset) -> None:
        with self._connect() as db:
            db.execute("INSERT INTO datasets VALUES (?, ?, ?) ON CONFLICT(dataset_hash) DO NOTHING",
                       (dataset.dataset_hash, dataset.source, dataset.model_dump_json()))

    def get_dataset(self, dataset_hash: str) -> Dataset | None:
        with self._connect() as db:
            row = db.execute("SELECT body FROM datasets WHERE dataset_hash = ?", (dataset_hash,)).fetchone()
        return Dataset.model_validate_json(row[0]) if row else None

    def user_datasets(self) -> list[Dataset]:
        with self._connect() as db:
            rows = db.execute("SELECT body FROM datasets WHERE source = 'user' ORDER BY rowid").fetchall()
        return [Dataset.model_validate_json(r[0]) for r in rows]

    def create_run(self, run: Run) -> None:
        with self._connect() as db:
            db.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?)",
                       (run.run_id, run.config.dataset_hash, run.status.value, run.started_at, run.owner_pid,
                        run.model_dump_json()))

    def finish_run(self, run: Run) -> None:
        with self._connect() as db:
            db.execute("UPDATE runs SET status = ?, body = ? WHERE run_id = ?",
                       (run.status.value, run.model_dump_json(), run.run_id))

    def import_run(self, run: Run, dataset: Dataset, outcomes: list[Outcome]) -> bool:
        """All or nothing. Returns False if this run is already stored."""
        self.save_dataset(dataset)
        with self._connect() as db:
            if db.execute("SELECT 1 FROM runs WHERE run_id = ?", (run.run_id,)).fetchone():
                return False
            db.execute("INSERT INTO runs VALUES (?, ?, ?, ?, NULL, ?)",
                       (run.run_id, dataset.dataset_hash, run.status.value, run.started_at, run.model_dump_json()))
            db.executemany("INSERT INTO outcomes VALUES (?, ?, ?, ?, ?, ?)", [self._row(o) for o in outcomes])
        return True

    @staticmethod
    def _row(o: Outcome) -> tuple:
        return (o.run_id, o.model_id, o.case_id, o.trial_index, o.status.value, o.model_dump_json())

    def add_outcome(self, outcome: Outcome) -> None:
        """A second result for the same run, model, case and trial raises sqlite3.IntegrityError."""
        with self._connect() as db:
            db.execute("INSERT INTO outcomes VALUES (?, ?, ?, ?, ?, ?)", self._row(outcome))

    def get_run(self, run_id: str) -> Run | None:
        with self._connect() as db:
            row = db.execute("SELECT body FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return Run.model_validate_json(row[0]) if row else None

    def list_runs(self) -> list[Run]:
        with self._connect() as db:
            rows = db.execute("SELECT body FROM runs ORDER BY started_at DESC").fetchall()
        return [Run.model_validate_json(r[0]) for r in rows]

    def outcomes(self, run_id: str) -> list[Outcome]:
        with self._connect() as db:
            rows = db.execute("SELECT body FROM outcomes WHERE run_id = ? ORDER BY rowid", (run_id,)).fetchall()
        return [Outcome.model_validate_json(r[0]) for r in rows]

    def outcome_counts(self, run_id: str) -> dict[str, int]:
        with self._connect() as db:
            return dict(db.execute("SELECT status, COUNT(*) FROM outcomes WHERE run_id = ? GROUP BY status", (run_id,)))

    def mark_interrupted(self) -> int:
        """Runs whose process has gone can never finish, so stop showing them as running."""
        changed = 0
        with self._connect() as db:
            for run_id, pid, body in db.execute(
                "SELECT run_id, owner_pid, body FROM runs WHERE status = ?", (RunStatus.RUNNING.value,)
            ).fetchall():
                if not _alive(pid):
                    data = json.loads(body) | {"status": RunStatus.INTERRUPTED.value,
                                               "note": "The program closed before this run finished"}
                    db.execute("UPDATE runs SET status = ?, body = ? WHERE run_id = ?",
                               (RunStatus.INTERRUPTED.value, json.dumps(data), run_id))
                    changed += 1
        return changed

    def clear_user_data(self) -> None:
        """Remove uploaded datasets and every run made here. Saved benchmark runs are re-imported at startup."""
        with self._connect() as db:
            db.execute("DELETE FROM outcomes")
            db.execute("DELETE FROM runs")
            db.execute("DELETE FROM datasets")
        with self._connect() as db:
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        vacuum = sqlite3.connect(self.path, isolation_level=None)
        try:
            vacuum.execute("VACUUM")
        finally:
            vacuum.close()
