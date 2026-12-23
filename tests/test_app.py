import json
import os
import time

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src import config
from src.core import reports
from src.ui import pages
from tests.helpers import run_fake, yes_no_dataset


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_DB_PATH", str(tmp_path / "app.sqlite3"))
    monkeypatch.setenv("LAB_OLLAMA_URL", "http://127.0.0.1:9")  # nothing listens here
    monkeypatch.setenv("LAB_PUBLIC_DEMO", "0")
    monkeypatch.setattr(config, "SAVED_RUNS_DIR", tmp_path / "saved")
    pages.adapters.clear()
    return AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=30).run()


def ok(app):
    assert not app.exception, app.exception
    return app


def visit(app, page):
    return ok(app.sidebar.radio(key="page").set_value(page).run())


def press(app, text):
    return ok(next(b for b in app.button if b.label == text).click().run())


def texts(app):
    kinds = (app.markdown, app.subheader, app.warning, app.info, app.success, app.error, app.caption)
    return "\n".join(str(e.value) for kind in kinds for e in kind)


def wait_for_run(app):
    for _ in range(60):
        if "still" not in texts(app) and not any(b.label == "Stop after the current request" for b in app.button):
            return app
        time.sleep(0.25)
        ok(app.run())
    raise AssertionError("run did not finish")


def test_every_page_has_an_empty_state(app):
    assert "No real-model benchmark has been saved yet" in texts(app)
    for page in ("Compare", "Failure explorer", "Export"):
        assert "No experiments yet" in texts(visit(app, page))


def test_demo_flow_through_every_screen(app):
    wait_for_run(press(app, "Load demo"))
    press(app, "See results")
    assert "SIMULATED" in texts(app) and "percentage points more accurate" in texts(app)
    assert len(app.get("plotly_chart")) == 4
    press(app, "Inspect failures")
    assert "results match" in texts(app) and app.code
    assert "Experiment report" in texts(visit(app, "Export")) and len(app.get("download_button")) == 4
    visit(app, "Overview")
    assert app.dataframe[0].value.iloc[0]["Planned"] == 144


def test_run_screen_validates_and_reports_missing_ollama(app):
    visit(app, "Run experiment")
    assert "144 results planned" in texts(app)
    app.multiselect(key="models_Offline demo").set_value([]).run()
    assert "Choose at least one model" in texts(ok(app))
    app.get("button_group")[0].set_value("Live AI").run()
    assert "Could not connect to Ollama" in texts(ok(app))


def test_dataset_screen_saves_custom_cases_and_clears_them(app):
    visit(app, "Dataset builder")
    press(app, "Check and save")
    assert "Saved 'My cases' with 2 cases" in texts(app)
    assert any("My cases" in o for o in app.selectbox[0].options)
    app.checkbox[0].check().run()
    press(app, "Delete my data")
    assert not any("My cases" in o for o in app.selectbox[0].options)


def test_saved_real_run_becomes_the_opening_screen(app, tmp_path, monkeypatch):
    run, data, outcomes, _ = run_fake(tmp_path, lambda m, p, n: "yes" if m == "b" else "no", data=yes_no_dataset())
    (tmp_path / "saved").mkdir()
    (tmp_path / "saved" / "x.json").write_text(reports.bundle_json(run, data, outcomes))
    fresh = ok(AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=30).run())
    assert "SAVED BENCHMARK" in texts(fresh) and "100.0 percentage points" in texts(fresh)


def test_public_demo_has_no_live_mode_and_isolates_sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_PUBLIC_DEMO", "1")
    monkeypatch.setenv("LAB_DB_PATH", str(tmp_path / "never.sqlite3"))
    monkeypatch.setattr(config, "SAVED_RUNS_DIR", tmp_path / "saved")
    pages.adapters.clear()
    one, two = (ok(AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=30).run()) for _ in range(2))
    wait_for_run(press(one, "Load demo"))
    assert "Live AI is turned off" in texts(visit(one, "Run experiment"))
    assert "No experiments yet" in texts(visit(two, "Compare"))
    assert not (tmp_path / "never.sqlite3").exists()
    pages.adapters.clear()


def test_custom_editor_starter_rows_are_valid():
    assert all(json.loads(row["evaluator_config"]) for row in pages.STARTER)


@pytest.mark.parametrize("address,mode", [(None, "1"), ("0.0.0.0", "1"), ("localhost", "0")])
def test_public_mode_is_the_default_unless_bound_to_this_computer(tmp_path, monkeypatch, address, mode):
    monkeypatch.setenv("LAB_PUBLIC_DEMO", "x")  # registers the original value for clean-up
    monkeypatch.delenv("LAB_PUBLIC_DEMO")
    monkeypatch.setenv("LAB_DB_PATH", str(tmp_path / "a.sqlite3"))
    original = st.get_option
    monkeypatch.setattr(st, "get_option", lambda key: address if key == "server.address" else original(key))
    pages.adapters.clear()
    app = ok(AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=30).run())
    assert os.environ["LAB_PUBLIC_DEMO"] == mode
    assert ("Public demo" in texts(app)) == (mode == "1")
    pages.adapters.clear()
