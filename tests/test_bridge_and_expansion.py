from shm import config as C
from shm.bridge import fleet_bridge, site_bridge
from shm.expansion import expansion


def test_fleet_bridge_adds_up_to_the_dollar(analysis):
    b = fleet_bridge(analysis)
    assert b["target"] + sum(s["value"] for s in b["steps"]) == b["actual"] == 25379
    values = {s["site"]: s["value"] for s in b["steps"]}
    assert values["A"] > 0 and all(values[s] < 0 for s in "BCD")
    assert [s["value"] for s in b["steps"] if s["value"] < 0] == sorted(v for v in values.values() if v < 0)  # biggest loss first


def test_site_bridges_add_up_and_split_before_and_after_the_issue(analysis):
    for s in C.SITES:
        b = site_bridge(analysis, s)
        assert b["target"] + sum(x["value"] for x in b["steps"]) == b["actual"]
    b = site_bridge(analysis, "B")
    assert b["steps"][0]["value"] > 0 > b["steps"][1]["value"]
    assert b["steps"][1]["label"] == "Sensor drift since Nov 29"
    assert site_bridge(analysis, "D")["steps"][1]["label"].startswith("Low CIP flow")


def test_expansion_waits_for_a_healthy_site(fleet, analysis):
    rows = {r["site"]: r for r in expansion(analysis, fleet)}
    for s, r in rows.items():
        assert r["open"] == C.SITES[s]["circuits"] - 1
        assert abs(r["potential_year"] - r["open"] * analysis["case"][s] * C.CIRCUIT_FACTOR * C.WEEKS_PER_YEAR) < 1e-6
        assert 0 < r["cash_year"] < r["potential_year"]
    assert [s for s, r in rows.items() if r["ready"]] == ["A"]
