"""The app as a whole: every page renders, and an impossible input is caught instead of crashing."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.mark.parametrize("page", ["plant", "exec", "intake", "note"])
def test_page_renders(page):
    at = AppTest.from_file(APP, default_timeout=240)
    at.session_state["goto"] = page
    at.run()
    assert not at.exception


def test_all_zero_costs_fall_back_to_defaults():
    at = AppTest.from_file(APP, default_timeout=240)
    at.run()
    for box in at.number_input:
        box.set_value(0.0)
    at.run()
    assert not at.exception
    assert any("no business case" in w.value for w in at.warning)
