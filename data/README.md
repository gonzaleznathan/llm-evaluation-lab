# Data provenance

`fixtures/curated_suite.jsonl` holds 72 synthetic cases, 24 in each of three categories. It was written by
`scripts/generate_fixtures.py` with seed `20261223`; the same seed always produces the same file.

- **SHA-256 of canonical content:** `818e776125b27a0b206edf2c0fe161c34ad4763efc9b50b8fdbfd05d75460bea`
- **Gold answers:** calculated from the source record (numeric, JSON) or by the written rules (classification). No AI model produced or checked them.
- **People, orders and tickets:** invented. No real customer data is used.
- **Deliberate difficulties:** mixed capitals, extra spaces, tickets matching several rules, missing values, corrections, and malformed JSON in the input.

| Field | Meaning |
|---|---|
| `case_id` | Unique ID |
| `category` | `numeric_qa`, `classification` or `json_extraction` |
| `difficulty` | Optional: `easy`, `medium` or `hard`, assigned by template, not measured |
| `input` | Prompt sent to the model |
| `expected` | Gold answer |
| `evaluator_type` | `exact_match`, `numeric_tolerance` or `json_schema` |
| `evaluator_config` | Scoring options |
| `tags` | Labels for filtering |

In CSV uploads, `evaluator_config` and `tags` are JSON text. `expected` is JSON text too, except for `exact_match`, where it is plain text.

`saved_runs/` holds recorded experiments exported by the app or `scripts/evaluate.py`. `pricing.json` holds the editable price table.
