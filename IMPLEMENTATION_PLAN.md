# Implementation Plan: LLM Evaluation Lab

Status: **approved 2026-12-23; MVP built**. Results are in `docs/handoff.md`; the two-model benchmark is still to run. Model downloads are confirmed separately.
Source specification: `1_LLM_Evaluation_Lab.md`. Plan date: 2026-12-23.

## 1. What we are building

A local web app that gives AI models a fixed set of questions with known answers, scores the replies, and compares models with honest statistics.

- **Offline demo (default):** no network and no AI model. Two simple rule-based programs answer the questions, always labeled "simulated".
- **Live mode (opt-in):** two real open models running on this Mac through Ollama. No API key, no paid service.

## 2. Starting point (checked 2026-12-23)

The folder held only the specification, and was not a Git repository.

| Item | Found | Action |
|---|---|---|
| Computer | Apple M1 Pro, 8 CPU / 14 GPU cores, 16 GB memory, macOS 26.6.2 | Enough for models up to about 8B parameters |
| Disk | 112 GB free | Enough |
| Python | 3.9.12 (Anaconda, Intel build) | Use the 3.12 already on this Mac in an isolated `.venv` |
| Git | Installed, blocked by an unaccepted Xcode license; no name/email set | Use Apple's Command Line Tools copy; placeholder identity for this repository only |
| Ollama | App 0.33.3 installed and running; its terminal shortcut points to an old location | Works as is; the app uses its local web address, not the shortcut |
| Models | `llama3` (8B), `llama2` (7B), both from 2024 | Leave alone; download the pair below |

## 3. Models to compare

| Role | Ollama tag | Download | License |
|---|---|---|---|
| Small | `qwen2.5:1.5b` | about 1.0 GB | Apache 2.0 |
| Larger | `qwen2.5:7b` | about 4.7 GB | Apache 2.0 |

Both come from the same model family, so the comparison is mostly about size rather than different makers or training recipes. They are not the newest models; the aim is a clean experiment, not a leaderboard. The 7B model should fit in 16 GB, but this is untested here. If it swaps heavily or fails, the fallback is `qwen2.5:3b` (1.9 GB, more restrictive Qwen license), recorded in `DECISIONS.md`.

Models run one after the other, not together, to limit memory use. The run manifest records each model's exact digest.

## 4. Key design decisions

**Layout.** `app.py` (Streamlit screens only), with logic in `src/`: `config.py`, `schemas.py`, `storage.py`, `core/` (`datasets`, `evaluators`, `runners`, `metrics`, `reports`) and `providers/` (`base`, `offline`, `ollama`).

**Dependencies.** Streamlit, Pydantic, pandas, NumPy, Plotly, jsonschema, httpx, pytest and ruff. Exact versions pinned in `requirements.txt` after a clean install succeeds on Python 3.12.

**Dataset.** 72 synthetic cases, 24 in each of three categories: numeric QA, classification, JSON extraction. Answers are computed from source records or fixed rules, never by an AI model. Edge cases cover mixed capitals, extra whitespace, ambiguous wording settled by a stated rule, and malformed JSON in the input. The dataset hash is stored with every run.

**Offline baselines.** `rules-full` and `rules-naive` read only the prompt, never the expected answer, so their mistakes are real. `rules-naive` also has a few fixed simulated timeouts, so the failure screens have something to show. Its latency, tokens and prices are labeled simulated.

**Scoring.** Exact match, numeric tolerance and JSON schema, as pure functions. For JSON, "valid structure" and "correct fields" are reported separately. A failed call has `passed = null`: it is excluded from covered-case accuracy but counts against all-attempt success. An evaluator crash is a separate status from a provider failure.

**Budgets.** Request, token and cost limits are frozen before the run and checked before every call, reserving that call's worst case. Retries (at most one, connection errors only) count as requests. If a cost limit is set but a price is unknown, the run is refused.

**Cost.** Unknown prices stay "unknown". For local models, an editable price entry of $0 is supplied with the note "no API fee; electricity and hardware not included". With both models at $0, the quality/cost chart says little, so a quality/latency chart sits beside it.

**Live settings.** Temperature 0, fixed seed, one trial, 60-second timeout and capped output length by default. One untimed warm-up request per model keeps loading time out of latency figures; it counts against the budget. The Ollama address is restricted to this computer.

**Portfolio presentation (added at approval).** The public app opens on a saved real benchmark, labeled with its date and hardware, with a plain-English finding generated from the stored outcomes. If there is no saved run, it says so. The README is written to be skimmed in 30 seconds.

**Statistics.** Pair by case, averaging trials within a case first. Report the mean accuracy difference with a 95% paired bootstrap interval (2,000 resamples of case IDs, fixed seed). McNemar's exact test appears only with one binary result per case. Too few pairs shows "not available"; three or more models shows an "exploratory" label.

**Data safety.** Uploads are limited in size and rows, stay on this computer, and can be cleared with one button. The local database is not committed.

## 5. Build phases

Each phase ends with tests and lint passing, then a commit. Nothing is pushed or published.

| Phase | Work | Finished when |
|---|---|---|
| **0. Setup** | Git repository, Python environment, pinned dependencies, `.gitignore`, `.env.example` | Clean install works |
| **A. Data and scoring** | Schemas, dataset generator, CSV/JSONL loading, hashing, evaluators | Tests cover correct, wrong and malformed cases |
| **B. Models and storage** | Adapter interface, offline baselines, Ollama adapter, budgets, timeouts, SQLite | Fault tests pass without network; small Ollama smoke test attempted |
| **C. Runner and statistics** | Bounded runner with cancel, command-line tool, metrics, CSV/JSON/Markdown exports | Exports reproduce the stored counts |
| **D. App screens** | Overview, Dataset builder, Run, Compare, Failure explorer, Export, "How it works", "Limitations" | Full offline flow works in the real app |
| **E. Evidence and docs** | Live benchmark, case study, README, architecture, demo script, handoff, CI file, screenshots | Every figure traces to a saved run |

The CI file will be written and its commands run locally. It cannot be proven on GitHub until you choose to publish.

## 6. Acceptance tests

Each will be reported at the end as **passing, failing or unverified**.

| # | Test | Phase | How it is checked |
|---|---|---|---|
| 1 | At least 60 unique valid cases in 3+ categories; bad schema and duplicate IDs rejected with useful messages | A | pytest |
| 2 | All three evaluators handle correct, wrong and malformed replies; valid JSON with wrong fields can fail | A | pytest |
| 3 | Both offline baselines finish the same cases, save outcomes and show a comparison; same seed gives identical scores | C, D | pytest, app |
| 4 | Failed or timed-out calls stay visible, lower all-attempt success and have no invented token count; exceeding the budget stops calls | B, C | pytest with injected faults |
| 5 | Bootstrap repeats exactly for the same seed; identical scores give zero difference and zero-width interval; McNemar hidden when not applicable | C | pytest |
| 6 | CSV and manifest reproduce the summary counts; empty or partial runs show their coverage | C, D | pytest, reopening exports |
| 7 | Live smoke test on a small capped sample records provider, model, usage and errors | B, E | Real Ollama run |

Also checked: every screen through Streamlit AppTest and by hand in a browser, unsupported or empty uploads, Ollama not running, and cancelling mid-run.

## 7. Known limits

- 72 synthetic cases can reveal large differences between models, not small ones, and do not represent real-world use.
- Latency applies only to this Mac and what else it was running.
- Even with a fixed seed, live model replies may vary between Ollama versions. Only offline scoring is guaranteed repeatable.

Out of scope: AI-as-judge, paid providers, user accounts, hosting, publishing.

## 8. Still open

1. Permission to download the two models (about 5.7 GB).
2. The Git email to use before publishing.
