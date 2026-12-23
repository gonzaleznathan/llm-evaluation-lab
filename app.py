"""Streamlit entry point: streamlit run app.py"""

import streamlit as st

from src import config
from src.ui.pages import PAGES, active_job, storage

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
