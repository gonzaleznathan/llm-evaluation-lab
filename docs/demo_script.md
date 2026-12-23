# 90-second demo script

1. **Overview (15 s).** "This compares language models on questions with known answers. The answers are calculated from source records, not written by an AI. This is a saved run of two real open models on my Mac." Press **Explore these results**.
2. **Finding (25 s).** "The larger model got 59 of 72 and the smaller 52. The interval excludes zero, but the exact test gives p = 0.065, so I call it borderline and would want more cases before choosing."
3. **Trade-off (15 s).** Scroll to the speed chart. "It also took about 3.7 times as long to reply."
4. **Failure explorer (20 s).** Open `json-020`. "The larger model returned perfectly valid JSON, but it wrote 'Jordan Lee from Tampa' as the name. Valid format is not the same as a right answer."
5. **Run something (15 s).** On Overview, press **Load demo**. "Anyone can try the workflow without a model. These two are rule-based programs, and the app labels them as simulated."

## Questions to be ready for

- Why pair the cases instead of comparing two separate averages?
- Why can the bootstrap interval and McNemar's test point different ways?
- Why average repeated trials within a case first?
- When is McNemar's test not appropriate?
- What can 72 synthetic cases not tell you?
- Why is an unknown cost shown as unknown and not as zero?
