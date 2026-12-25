from pathlib import Path

import pytest

from shm.intake import intake_report

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "pilot-sample"


@pytest.fixture(scope="module")
def report():
    return intake_report(SAMPLE)


def test_finds_every_planted_problem_and_nothing_else(report):
    sc = report["score"]
    assert sc["injected"] >= 10 and sc["found"] == sc["injected"] and sc["false_alarms"] == 0


def test_gateway_clock_offset_is_measured_not_just_flagged(report):
    clock = [f for f in report["findings"] if f["check"] == "Clock offset"]
    assert [f["site"] for f in clock] == ["D"] and "+38 s" in clock[0]["evidence"] and "NTP" in clock[0]["evidence"]


def test_each_raw_problem_is_reported_once_with_evidence(report):
    checks = {(f["site"], f["check"]) for f in report["findings"]}
    assert {("A", "Frozen transmitter"), ("C", "Text in a numeric tag"), ("B", "Late upload")} <= checks
    frozen = [f for f in report["findings"] if f["check"] == "Frozen transmitter"]
    assert len(frozen) == 1 and "2 caustic washes" in frozen[0]["evidence"]


def test_every_source_is_put_on_one_clock(report):
    assert {s["clock"] for s in report["sources"] if s["system"] == "Laminar sensor feed"} == {"UTC"}
    assert all(s["rows"] > 0 for s in report["sources"])


def test_saved_report_matches_a_fresh_run(report):
    import json

    saved = json.loads((SAMPLE / "intake_report.json").read_text(encoding="utf-8"))
    assert saved["score"] == report["score"]
    assert [f["evidence"] for f in saved["findings"]] == [f["evidence"] for f in report["findings"]]
