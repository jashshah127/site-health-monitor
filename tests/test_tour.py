from shm import config as C
from ui.tour import STEPS

PAGES = {"exec", "fleet", "site", "handover", "gate", "migration", "note", "method"}


def test_every_tour_step_points_at_a_real_page_site_and_model():
    assert {s["page"] for s in STEPS} <= PAGES
    assert all(s["site"] in C.SITES for s in STEPS if "site" in s)
    assert all(s["cand"] in C.MODELS for s in STEPS if "cand" in s)
    assert STEPS[0]["page"] == "exec" and STEPS[-1]["title"] == "Your turn"
