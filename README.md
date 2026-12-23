# LLM Evaluation Lab

Compare language models on questions with known answers, and see how certain the difference is.

**Try it in two minutes, with no AI model, API key or network:** open the app and press **Load demo**.

![Compare screen showing the simulated offline demo](docs/images/compare.jpg)

*The screenshot shows the offline demo, which compares two rule-based programs and is labeled as simulated. A two-model benchmark with real models has not been run yet.*

## Why it is more than a leaderboard

- **Known answers.** 72 synthetic cases whose answers are calculated from source records or written rules, never by an AI.
- **Fair comparison.** Models are compared on the same cases, with a 95% paired bootstrap interval and McNemar's exact test.
- **Failures count.** Timeouts and errors stay visible. Accuracy on answered cases and success across all attempts are reported separately.
- **Hard limits.** Request, token and cost limits are checked before every call.
- **Reproducible.** Settings, dataset hash and model digest are saved before the first request and exported with the results.

## Quick start

Needs Python 3.12 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
streamlit run app.py
```

The curated dataset is included. `python scripts/generate_fixtures.py` rebuilds the identical file.

## Run real models (free, on your own computer)

Install [Ollama](https://ollama.com), then download the two default models (about 5.7 GB):

```bash
ollama pull qwen2.5:1.5b
ollama pull qwen2.5:7b
```

Choose **Run experiment → Live AI**, or use the command line:

```bash
python scripts/evaluate.py --live --limit 12   # small trial
python scripts/evaluate.py --live              # all 72 cases per model
```

To show a finished run on the app's opening screen, copy its `bundle.json` into `data/saved_runs/`.

Settings are environment variables, listed in [.env.example](.env.example). The app does not read `.env` files by itself.

## Checks

```bash
scripts/check.sh
```

This runs the linter and all tests, without calling a model.

## More

- [Case study](docs/case_study.md): method, actual results and limits
- [Architecture](docs/architecture.md)
- [Demo script](docs/demo_script.md): a 90-second walkthrough
- [Acceptance tests and handoff](docs/handoff.md): what passes and what is unverified
- [Public hosting](docs/deployment.md)
- [Data provenance](data/README.md) and [design decisions](DECISIONS.md)

This is an independent portfolio project built with AI assistance, not a production service.
