# Architecture

```mermaid
flowchart LR
  UI[Streamlit app] --> RM[Background run manager]
  CLI[scripts/evaluate.py] --> R[Runner]
  RM --> R
  D[Datasets: validate and hash] --> R
  R --> B[Budget check]
  B --> A{Adapter}
  A --> O[Offline rule-based baselines]
  A --> L[Ollama on this computer]
  R --> E[Evaluators: pure scoring]
  R --> S[(SQLite)]
  S --> M[Metrics: paired statistics]
  M --> UI
  M --> X[CSV, JSON and Markdown exports]
```

| Part | Responsibility |
|---|---|
| `src/schemas.py` | Validated records for cases, runs and outcomes |
| `src/core/datasets.py`, `fixtures.py` | Loading, validation, hashing, synthetic data |
| `src/core/evaluators.py` | Exact, numeric and JSON scoring, with no I/O |
| `src/core/budget.py`, `runners.py` | Limits, retries, cancellation, saving each outcome |
| `src/core/metrics.py`, `reports.py` | Statistics and exports |
| `src/providers/` | One interface; offline and Ollama implementations |
| `src/storage.py` | SQLite access |
| `src/ui/` | Screens and charts only |

## Order of events in a run

1. The settings are validated and each model is confirmed to exist.
2. The run manifest is saved.
3. Each real model gets one unscored warm-up request, so loading time is not measured as answer time.
4. Before every request, its worst-case tokens and cost are reserved against the limits.
5. Each outcome is saved as it arrives. The database rejects a second result for the same run, model, case and trial.
6. A model that fails five times in a row is stopped, and its remaining cases show as never attempted.

## Trust boundaries

- Uploads and model replies are data. They are never executed, and replies are shown as plain text.
- The Ollama address must be on this computer.
- Uploaded JSON Schemas cannot use references or patterns, which could reach the network or hang the scorer.
- Error messages shown to users never include raw provider responses.
