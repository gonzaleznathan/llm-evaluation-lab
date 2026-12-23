# Decisions and deviations

| Date | Decision | Why |
|---|---|---|
| 2026-12-23 | Python 3.12 instead of the planned 3.13 | 3.12 was already on the development Mac. NumPy 2.5 needs 3.12 or newer. |
| 2026-12-23 | Commits use the placeholder email `nathan@example.invalid` | Keeps a private address out of history. Replace before publishing. |
| 2026-12-23 | One request at a time instead of a concurrent queue | Parallel local calls would compete for the same GPU and distort latency. |
| 2026-12-23 | Offline baselines are rule-based solvers that see only the prompt | Their errors are computed, not scripted. Only their timeouts, tokens, latency and prices are simulated. |
| 2026-12-23 | Ollama's forced-JSON mode is not used | The benchmark measures whether a model follows the format by itself. |
| 2026-12-23 | McNemar's exact test is computed directly instead of with SciPy | SciPy slowed start-up for one short formula. Results matched SciPy for every table with up to 39 discordant cases per side. |
| 2026-12-23 | The headline says "borderline" when the interval excludes zero but McNemar's p is 0.05 or more | Added after the first benchmark, where the two methods disagreed. It only makes claims more cautious. |
| 2026-12-23 | Simulated baselines and real models cannot share a run, and a run has at most three models | Prevents misleading comparisons and keeps chart colors distinguishable. |
