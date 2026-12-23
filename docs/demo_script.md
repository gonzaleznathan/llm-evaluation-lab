# 90-second demo script

1. **Overview (15 s).** "This compares language models on questions with known answers. The answers are calculated from source records, not written by an AI." Press **Load demo**.
2. **Label (10 s).** "These two are simple rule-based programs, clearly marked as simulated. They let anyone try the workflow without a model."
3. **Compare (30 s).** Read the headline aloud. "The interval matters more than the single number. It resamples cases because both systems saw the same questions." Point to covered-case accuracy and all-attempt success. "They differ because timeouts count against the second one."
4. **Failure explorer (20 s).** Open `json-017`. "Both replies are valid JSON with the right structure, but the quantity is wrong: they missed the correction in the text. Valid format is not the same as a right answer."
5. **Export (15 s).** Open the report. "Settings, dataset hash, results and caveats are exported together, so someone else can check them."

If a real benchmark has been saved, start from it on Overview and use the offline demo only for the live part.

## Questions to be ready for

- Why pair the cases instead of comparing two separate averages?
- Why average repeated trials within a case first?
- When is McNemar's test not appropriate?
- What can 72 synthetic cases not tell you?
- Why is an unknown cost shown as unknown and not as zero?
