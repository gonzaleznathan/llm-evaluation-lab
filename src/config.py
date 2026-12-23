"""Settings and hard limits. Environment variables are the only external configuration."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_PATH = ROOT / "data" / "fixtures" / "curated_suite.jsonl"
SAVED_RUNS_DIR = ROOT / "data" / "saved_runs"
PRICING_PATH = ROOT / "data" / "pricing.json"

FIXTURE_SEED = 20261223
MAX_UPLOAD_BYTES = 1_000_000
MAX_CASES = 500
MAX_INPUT_BYTES = 6_000
MAX_TRIALS = 3
MAX_MODELS = 3  # also the most series the chart colors can separate safely
MAX_OUTPUT_TOKENS = 1_024
MAX_REQUESTS = 5_000
MAX_TOKENS = 5_000_000


def db_path() -> Path:
    path = Path(os.environ.get("LAB_DB_PATH", "var/lab.sqlite3"))
    return path if path.is_absolute() else ROOT / path


def ollama_url() -> str:
    return os.environ.get("LAB_OLLAMA_URL", "http://127.0.0.1:11434")


def ollama_models() -> list[str]:
    raw = os.environ.get("LAB_OLLAMA_MODELS", "qwen2.5:1.5b,qwen2.5:7b")
    return [m.strip() for m in raw.split(",") if m.strip()]


def public_demo() -> bool:
    return os.environ.get("LAB_PUBLIC_DEMO", "0") == "1"
