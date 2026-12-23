# Experiment report: run-20261223-171728-3c6416

## Finding

ollama/qwen2.5:7b was 9.7 percentage points more accurate than ollama/qwen2.5:1.5b on 72 shared cases (95% interval 1.4 to 18.1). The evidence is borderline: an exact test gives p = 0.065.

## Methods

- **Dataset:** Curated synthetic suite, 72 cases, SHA-256 `818e776125b27a0b206edf2c0fe161c34ad4763efc9b50b8fdbfd05d75460bea`
- **Status:** completed
- **Started / finished:** 2026-12-23T17:17:28+00:00 / 2026-12-23T17:18:35+00:00
- **Settings:** 1 trial(s), temperature 0, seed 42, up to 256 output tokens, 60 s timeout
- **Computer:** Apple M1 Pro
- **Scoring version:** 1.0.0
- **Uncertainty:** paired bootstrap over cases, 2,000 replicates, seed 12345

## Results

| Model | Planned | Attempted | Scored | Correct | Covered-case accuracy | All-attempt success | Valid JSON | p50 | p95 | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| ollama/qwen2.5:1.5b | 72 | 72 | 72 | 52 | 72.2% | 72.2% | 24/24 | 136 ms | 444 ms | $0 |
| ollama/qwen2.5:7b | 72 | 72 | 72 | 59 | 81.9% | 81.9% | 24/24 | 497 ms | 1,315 ms | $0 |

Covered-case accuracy ignores failed requests. All-attempt success counts them against the model.

### Accuracy by category

| Model | classification | json_extraction | numeric_qa |
|---|---|---|---|
| ollama/qwen2.5:1.5b | 70.8% (n=24) | 100.0% (n=24) | 45.8% (n=24) |
| ollama/qwen2.5:7b | 83.3% (n=24) | 95.8% (n=24) | 66.7% (n=24) |

### Result counts

| Model | correct | wrong | invalid | timeout | provider_error | evaluator_error |
|---|---|---|---|---|---|---|
| ollama/qwen2.5:1.5b | 52 | 20 | 0 | 0 | 0 | 0 |
| ollama/qwen2.5:7b | 59 | 13 | 0 | 0 | 0 | 0 |

## Paired comparisons

**ollama/qwen2.5:7b minus ollama/qwen2.5:1.5b:** +9.7 points, 95% interval +1.4 to +18.1, 72 shared cases, 0 excluded. McNemar exact p = 0.06543 (2 cases only the first got right, 9 only the second).

## Caveats

- Synthetic cases do not represent real-world use, and this suite can only detect fairly large differences.
- The interval reflects which cases were chosen, not changes between model versions or computers.
- Failed requests are left out of paired differences, which can favor a model that fails on hard cases.
- Valid JSON means the structure was right, not that the values were.
- Latency depends on this computer and what else it was running.

Price sources:

- ollama/qwen2.5:1.5b: Runs locally: no API fee; electricity and hardware not included (2026-12-23)
- ollama/qwen2.5:7b: Runs locally: no API fee; electricity and hardware not included (2026-12-23)
