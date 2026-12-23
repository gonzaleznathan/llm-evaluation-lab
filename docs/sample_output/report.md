# Experiment report: run-20261223-165557-e4db91

> **SIMULATED: rule-based programs, not AI models. Latency, tokens and prices are simulated.**

## Finding

offline/rules-full was 41.2 percentage points more accurate than offline/rules-naive on 68 shared cases (95% interval 29.4 to 52.9).

## Methods

- **Dataset:** Curated synthetic suite, 72 cases, SHA-256 `818e776125b27a0b206edf2c0fe161c34ad4763efc9b50b8fdbfd05d75460bea`
- **Status:** completed
- **Started / finished:** 2026-12-23T16:55:57+00:00 / 2026-12-23T16:55:58+00:00
- **Settings:** 1 trial(s), temperature 0, seed 42, up to 256 output tokens, 60 s timeout
- **Computer:** Apple M1 Pro
- **Scoring version:** 1.0.0
- **Uncertainty:** paired bootstrap over cases, 2,000 replicates, seed 12345

## Results

| Model | Planned | Attempted | Scored | Correct | Covered-case accuracy | All-attempt success | Valid JSON | p50 | p95 | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| offline/rules-full | 72 | 72 | 72 | 64 | 88.9% | 88.9% | 20/24 | 275 ms | 367 ms | $0.008743 |
| offline/rules-naive | 72 | 72 | 68 | 33 | 48.5% | 45.8% | 17/23 | 61 ms | 86 ms | unknown |

Covered-case accuracy ignores failed requests. All-attempt success counts them against the model.

### Accuracy by category

| Model | classification | json_extraction | numeric_qa |
|---|---|---|---|
| offline/rules-full | 100.0% (n=24) | 66.7% (n=24) | 100.0% (n=24) |
| offline/rules-naive | 59.1% (n=22) | 47.8% (n=23) | 39.1% (n=23) |

### Result counts

| Model | correct | wrong | invalid | timeout | provider_error | evaluator_error |
|---|---|---|---|---|---|---|
| offline/rules-full | 64 | 4 | 4 | 0 | 0 | 0 |
| offline/rules-naive | 33 | 29 | 6 | 4 | 0 | 0 |

## Paired comparisons

**offline/rules-naive minus offline/rules-full:** -41.2 points, 95% interval -52.9 to -29.4, 68 shared cases, 4 excluded. McNemar exact p = 7.451e-09 (28 cases only the first got right, 0 only the second).

## Caveats

- Synthetic cases do not represent real-world use, and this suite can only detect fairly large differences.
- The interval reflects which cases were chosen, not changes between model versions or computers.
- Failed requests are left out of paired differences, which can favor a model that fails on hard cases.
- Valid JSON means the structure was right, not that the values were.
- Latency depends on this computer and what else it was running.

Price sources:

- offline/rules-full: Simulated price for the offline demo, not a real product (2026-12-23)
- offline/rules-naive: Simulated price for the offline demo, not a real product (2026-12-23)
