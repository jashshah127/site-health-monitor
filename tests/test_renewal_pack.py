import re

from shm import config as C
from shm.pipeline import analyze, inject
from shm.renewal_pack import build_renewal_pack, pack_content


def _pages(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?!s)", pdf))


def test_every_site_gets_a_two_page_pack_that_names_no_other_customer(fleet, analysis):
    for s in C.SITES:
        assert _pages(build_renewal_pack(analysis, fleet, s)) <= 2
        pc = pack_content(analysis, fleet, s)
        words = " ".join([pc["title"], pc["summary"], *[" ".join(r) for r in pc["timeline"]], *pc["goals"]])
        assert not [n for n in ("Site A", "Site B", "Site C", "Site D") if n != C.SITES[s]["name"] and n in words]


def test_site_b_pack_tells_the_renewal_story(fleet, analysis):
    pc = pack_content(analysis, fleet, "B")
    assert pc["summary"].startswith("Since go-live on Jun 22") and "99% of the $52,260 business case" in pc["summary"]
    assert pc["timeline"][0][0] == "Nov 29" and pc["timeline"][-1][1].startswith("Renew")
    assert pc["upgrade_ok"] and any("CIP circuits still on timers" in g for g in pc["goals"])


def test_a_pack_still_builds_during_a_safety_issue(fleet):
    faulted = inject(fleet, "A", "product", 150)
    a = analyze(faulted)
    pc = pack_content(a, faulted, "A")
    assert pc["kpis"][2]["value"] != "0" and "timer recipe" in pc["summary"]
    assert _pages(build_renewal_pack(a, faulted, "A")) <= 2
