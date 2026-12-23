# Optional public demo: Streamlit Community Cloud

**Not deployed or tested.** Publishing needs the owner's approval. Hosting steps can change, so check the
[official guide](https://docs.streamlit.io/deploy/streamlit-community-cloud).

1. Replace the placeholder commit email if you want commits linked to your profile, then push the repository to GitHub.
2. Create an app from the repository with `app.py` as the entry point and Python 3.12.
3. Add `LAB_PUBLIC_DEMO = "1"` to the app's secrets. Community Cloud should expose it as an environment variable.
4. Open the app and confirm the sidebar says "Public demo: offline mode only". If it does not, take the app down until it does.
5. If the host cannot reach the app, remove the `address = "localhost"` line in `.streamlit/config.toml`. That line keeps the app private on your own computer.

In public mode, live models are off and each visitor's data sits in a temporary database for that session.
Saved benchmarks in `data/saved_runs/` still appear.
