"""Rebuild the curated suite. The same seed always writes the same file."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402
from src.core.datasets import category_counts, dataset_hash, to_jsonl  # noqa: E402
from src.core.fixtures import generate_cases  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=config.FIXTURE_SEED)
    parser.add_argument("--out", type=Path, default=config.FIXTURE_PATH)
    args = parser.parse_args()
    cases = generate_cases(args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(to_jsonl(cases), encoding="utf-8")
    print(f"Wrote {len(cases)} cases to {args.out}")
    print(f"Categories: {category_counts(cases)}\nSHA-256: {dataset_hash(cases)}")
