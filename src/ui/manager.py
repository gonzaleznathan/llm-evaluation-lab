"""Runs experiments in the background so the page stays responsive. One run per database at a time."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field

from src.core.runners import Runner
from src.schemas import Dataset, Run, RunConfig


@dataclass
class Job:
    run: Run
    thread: threading.Thread | None = None
    cancel: threading.Event = field(default_factory=threading.Event)

    @property
    def active(self) -> bool:
        return self.thread is not None and self.thread.is_alive()


class RunManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def current(self, database: str) -> Job | None:
        job = self._jobs.get(database)
        return job if job and job.active else None

    def start(self, runner: Runner, cfg: RunConfig, dataset: Dataset) -> Run:
        database = str(runner.storage.path)
        with self._lock:
            if self.current(database):
                raise ValueError("Another experiment is still running")
            self._jobs = {k: j for k, j in self._jobs.items() if j.active}  # forget finished visitors' runs
            job = Job(runner.start(cfg, dataset))

            def work() -> None:
                try:
                    runner.execute(job.run, dataset, job.cancel)
                except Exception as exc:  # already recorded on the run; never log prompts or replies
                    logging.getLogger(__name__).error("Run %s failed: %s", job.run.run_id, type(exc).__name__)

            job.thread = threading.Thread(target=work, daemon=True, name=job.run.run_id)
            self._jobs[database] = job
            job.thread.start()
        return job.run
