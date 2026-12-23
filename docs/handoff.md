# Handoff: 23 December 2026

## Acceptance tests

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | 60+ unique valid cases in 3+ categories; bad schema and duplicate IDs rejected | **Passing** | 72 cases, 24 per category; `tests/test_core.py` |
| 2 | Three evaluators handle correct, wrong and malformed replies; valid JSON with wrong fields fails | **Passing** | `tests/test_core.py` |
| 3 | Two offline baselines finish the same cases, are stored and compared; same seed gives identical scores | **Passing** | `tests/test_integration.py`, `tests/test_app.py`, checked in a browser |
| 4 | Failures stay visible, lower all-attempt success, have no invented tokens; budget stops calls | **Passing** | `tests/test_evaluation.py` |
| 5 | Bootstrap repeats for a seed; identical scores give zero difference and width; McNemar hidden when inapplicable | **Passing** | `tests/test_evaluation.py` |
| 6 | CSV and manifest reproduce summary counts; partial runs show coverage | **Passing** | `tests/test_evaluation.py`; partial run checked in a browser |
| 7 | Optional live smoke test records provider, model, usage and errors | **Passing** | Small capped runs of `llama3:latest` and both Qwen models through Ollama 0.33.3. All replies reported usage; none failed, so error recording is tested only with simulated faults. |

## Real benchmark

`qwen2.5:1.5b` got 52 / 72 and `qwen2.5:7b` got 59 / 72. The difference is borderline; see the [case study](case_study.md). It is saved in `data/saved_runs/` and opens on the app's first screen. Memory swapping did not increase during the runs.

## Unverified or not done

| Item | Status | Next step |
|---|---|---|
| Public hosting | Live at https://nathan-llm-evaluation-lab.streamlit.app; opens signed out, and the overview, demo run, compare, failure and export screens were checked in a browser on 23 December 2026 | See [deployment.md](deployment.md) |
| Clicking downloads and uploading a file in a real browser | Unverified by hand; file contents and parsing are covered by tests | Try each once |

## Commands and results

| Command | Result |
|---|---|
| `scripts/check.sh` | Lint clean, 117 tests passed |
| Same, after a clean install from `requirements.txt`, before the benchmark was added | 112 tests passed, dataset file identical |
| `python scripts/evaluate.py` | 144 of 144 results; see [sample output](sample_output/report.md) |
| `python scripts/evaluate.py --live --limit 6` with `LAB_OLLAMA_MODELS=llama3:latest` | 6 of 6 replies, 4 correct |
| `python scripts/evaluate.py --live`, run twice | 144 of 144 replies each time, identical text |

Tested on macOS 26.6.2, Apple M1 Pro, Python 3.12.15 (Intel build). The automated tests also pass on Linux through GitHub Actions. Not tested on Windows.

## Features

| MVP screen | Included |
|---|---|
| Overview | Run list with counts and status, main finding, demo button, how it works, limitations |
| Dataset builder | Curated suite, JSONL/CSV upload with validation, filters, editable custom set, clear-data control |
| Run experiment | Models, trials, temperature, seed, limits, worst-case estimate, progress, stop button |
| Compare | Accuracy, valid JSON, coverage, latency, cost, four charts, paired statistics |
| Failure explorer | Filters, prompt, expected, raw and parsed replies, reasons, side-by-side view |
| Export | Report, CSV, manifest, reopenable bundle |

## Known limitations

- Requests run one at a time by design.
- See [case_study.md](case_study.md) for the limits of the method.

## Recommended next steps

1. Add more and harder cases to settle the borderline result.
2. Reproduce one result yourself and rehearse [demo_script.md](demo_script.md).
3. Make the repository public when ready.
