import pytest

from shm import config as C
from shm.pipeline import analyze, inject

EXPECTED = {"sensor": "sensor", "product": "safety", "pump": "plant", "heater": "heating"}


def test_each_scripted_site_gets_its_root_cause(analysis):
    assert {s: t["cause"] for s, t in analysis["triage"].items()} == {"A": "healthy", "B": "sensor", "C": "inputs", "D": "plant"}


def test_evidence_separates_findings_from_what_is_ruled_out(analysis):
    for t in analysis["triage"].values():
        assert {e["kind"] for e in t["evidence"]} <= {"finding", "ruled_out"} and t["evidence"]


def test_values_at_stake_are_whole_dollars(analysis):
    assert all(t["stake_week"] == round(t["stake_week"]) for t in analysis["triage"].values())


@pytest.mark.parametrize("site", list(C.SITES))
@pytest.mark.parametrize("fault", list(EXPECTED))
def test_an_injected_fault_is_caught_as_the_right_cause_with_no_spillover(fleet, analysis, site, fault):
    a = analyze(inject(fleet, site, fault, 150))
    t = a["triage"][site]
    assert t["cause"] == EXPECTED[fault]
    assert 0 <= t["first"][t["cause"]] - 150 <= 14
    assert all(a["triage"][s]["cause"] == analysis["triage"][s]["cause"] for s in C.SITES if s != site)


def test_early_calls_outrank_everything(fleet):
    t = analyze(inject(fleet, "B", "product", 150))["triage"]["B"]
    assert t["status"] == "Stop" and t["next_action"].startswith("Stop")
