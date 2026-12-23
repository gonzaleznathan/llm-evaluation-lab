from src.core.datasets import build_dataset, load_fixture
from src.core.evaluators import EVALUATOR_VERSION
from src.core.runners import Runner
from src.providers.base import ModelResponse, ProviderError
from src.schemas import Budget, RunConfig
from src.storage import Storage


class FakeAdapter:
    """Plays back a function (model, prompt, call number) -> text, or raises."""

    simulated = True

    def __init__(self, reply, needs_warmup=False):
        self.reply, self.needs_warmup, self.calls, self.released = reply, needs_warmup, [], []

    def describe(self, model):
        if model == "missing":
            raise ProviderError("not installed")
        return {"provider": "fake"}

    def generate(self, model, request):
        self.calls.append((model, request))
        return ModelResponse(self.reply(model, request.prompt, len(self.calls)), 10.0, 5, 2, "stop", True)

    def release(self, model):
        self.released.append(model)


def yes_no_dataset(size=12):
    rows = [(f"Row {i}", dict(case_id=f"c{i:02d}", category="classification", input=f"Question {i}", expected="yes",
                             evaluator_type="exact_match")) for i in range(size)]
    return build_dataset(rows, "yes/no")


def config_for(data, models, **extra):
    base = dict(model_ids=models, dataset_name=data.name, dataset_hash=data.dataset_hash,
                case_ids=[c.case_id for c in data.cases], budget=Budget(max_requests=1000, max_tokens=1_000_000),
                evaluator_version=EVALUATOR_VERSION)
    return RunConfig(**(base | extra))


def run_fake(tmp_path, reply, models=("fake/a", "fake/b"), data=None, cancel=None, warmup=False, progress=None, **extra):
    data = data or yes_no_dataset()
    storage, adapter = Storage(tmp_path / "t.sqlite3"), FakeAdapter(reply, warmup)
    runner = Runner(storage, {"fake": adapter})
    run = runner.execute(runner.start(config_for(data, list(models), **extra), data), data, cancel, progress)
    return run, data, storage.outcomes(run.run_id), adapter


__all__ = ["FakeAdapter", "config_for", "load_fixture", "run_fake", "yes_no_dataset"]
