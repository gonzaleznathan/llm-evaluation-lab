"""Streamlit entry point: streamlit run app.py"""

import os

import streamlit as st

from src import config
from src.ui.pages import PAGES, active_job, storage

# Safe by default: private features need the server to be reachable only from this computer.
if "LAB_PUBLIC_DEMO" not in os.environ:
    private = st.get_option("server.address") in ("localhost", "127.0.0.1", "::1")
    os.environ["LAB_PUBLIC_DEMO"] = "0" if private else "1"

st.set_page_config(page_title="LLM Evaluation Lab", page_icon="🔬", layout="wide")
db = storage()

if "goto" in st.session_state:
    st.session_state.page = st.session_state.pop("goto")
with st.sidebar:
    st.markdown("### 🔬 LLM Evaluation Lab")
    page = st.radio("Screen", list(PAGES), key="page", label_visibility="collapsed")
    if active_job(db):
        st.info("An experiment is running")
    st.caption("Public demo: offline mode only" if config.public_demo() else "Runs on this computer. Offline by default.")

if message := st.session_state.pop("flash", None):
    st.success(message)
PAGES[page](db)
