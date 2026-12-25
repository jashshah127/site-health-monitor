import re

from shm import config as C
from shm.brief import build_brief
from shm.notes import check_note
from shm.pdf import build_pdf
from shm.pipeline import analyze, inject
from shm.renewal import renewal_plan


def _pages(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?!s)", pdf))


def test_exec_summary_adds_up_and_fits_one_page(analysis):
    b = build_brief(analysis)
    assert b["stake_total"] == sum(t["stake_week"] for t in analysis["triage"].values())
    assert check_note(b["summary"], b["facts"], b["summary"])["ok"]
    assert "biggest renewal risk is Site B" in b["summary"]
    pdf = build_pdf(b, analysis["week"])
    assert pdf[:5] == b"%PDF-" and _pages(pdf) == 1


def test_exec_summary_leads_with_safety_and_still_fits_one_page(fleet):
    a = analyze(inject(fleet, "A", "product", 150))
    b = build_brief(a)
    assert b["summary"].startswith("Safety first") and b["decisions"][0].startswith("Today")
    assert _pages(build_pdf(b, a["week"])) == 1


def test_renewal_plan_for_site_b_ends_on_the_renewal_date(analysis):
    p = renewal_plan("B", analysis["triage"]["B"], analysis["day"])
    assert [x["phase"] for x in p["phases"]] == ["Fix", "Verify", "Prove value", "Renew"]
    assert p["phases"][-1]["end"] == C.SITES["B"]["renewal"] and p["cost"] > 0
    assert renewal_plan("A", analysis["triage"]["A"], analysis["day"]) is None
