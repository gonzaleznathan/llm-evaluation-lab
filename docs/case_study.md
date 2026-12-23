# Case study

## Problem

"Which model is better?" is often answered with one average. That hides failed requests, small samples and chance. This project measures the difference on identical questions and shows its uncertainty.

## Approach

- **Gold answers from code.** Each answer comes from the record or rule that produced the question, so no model grades itself.
- **Paired design.** Both models answer the same cases. Subtracting case by case removes the effect of some questions being harder than others.
- **Cases are the unit.** Repeated trials of a case are averaged first. Treating them as separate evidence would make the interval falsely narrow.
- **Two success rates.** Covered-case accuracy describes the replies received. All-attempt success also counts timeouts and errors.
- **Format and correctness are separate.** A reply can be perfectly valid JSON with the wrong value.

## Actual results

### Offline demo (simulated, not AI models)

Two rule-based programs on all 72 cases, 23 December 2026. Source: [sample output](sample_output/report.md).

| | rules-full | rules-naive |
|---|---|---|
| Correct / attempted | 64 / 72 | 33 / 72 |
| Covered-case accuracy | 88.9% | 48.5% |
| All-attempt success | 88.9% | 45.8% |
| Valid JSON | 20 / 24 | 17 / 23 |

Difference: 41.2 points in favor of rules-full, 95% interval 29.4 to 52.9, on 68 shared cases. Four cases were excluded because rules-naive had a simulated timeout. These numbers show that the platform works. They say nothing about any AI model.

### Live connection check (real model, too small to judge quality)

One local model, `llama3:latest` (8B, Q4_0), answered 6 cases on an Apple M1 Pro on 23 December 2026: 4 correct, 2 wrong, no failed requests. Usage was reported for every reply, and the median reply took 521 ms.

### Two-model benchmark

**Not run yet.** It needs `qwen2.5:1.5b` and `qwen2.5:7b`. No figures will appear here until it has been.

## Failure modes the project handles

- The baselines miss a stated correction and return valid JSON with the old quantity.
- Malformed input is passed through as malformed output, and is scored as invalid rather than wrong.
- During development, live code reloading made the app show 0% all-attempt success for a run that was fine. The cause was an identity comparison between two copies of the same status type. Comparisons now use values, reloading is off, and a regression test covers it.

## Limits

- Synthetic templates are narrow. Doing well here does not mean doing well on real work.
- 72 cases can show large differences, not small ones, and per-category samples of 24 are smaller still.
- The interval covers the choice of cases, not different prompts, model versions or computers.
- Leaving out failed cases can favor a model that fails on hard questions, so read coverage alongside accuracy.
- Quality and price change as providers update models. A result describes one version on one date.
- Local models have no API fee, but electricity and hardware are not free.

## Next steps

Run the two-model benchmark, add cases drawn from openly licensed real text, and test how much results change with prompt wording.
