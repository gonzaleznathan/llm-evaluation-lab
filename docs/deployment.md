# Public demo: Streamlit Community Cloud

**Live at https://nathan-llm-evaluation-lab.streamlit.app** since 23 December 2026, on Python 3.12. Hosting steps can change, so check the
[official guide](https://docs.streamlit.io/deploy/streamlit-community-cloud).

1. Make sure the repository is on GitHub.
2. At share.streamlit.io, choose **Create app** and select the repository, the `main` branch and `app.py`.
3. Optional: choose a short app URL. Under **Advanced settings**, use Python 3.12. No secrets are needed.
4. Open the app and confirm the sidebar says "Public demo: offline mode only".

The app uses public mode whenever it is not bound to `localhost`: live models are off and each visitor's data sits in a
temporary database for that session. Saved benchmarks in `data/saved_runs/` still appear.
