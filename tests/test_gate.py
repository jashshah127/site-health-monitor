from shm import config as C
from shm.gate import steps_to_prove, upper_bound
from shm.pipeline import analyze, inject


def test_exact_bounds():
    assert abs(upper_bound(0, 252) - (1 - 0.05 ** (1 / 252))) < 1e-12
    assert steps_to_prove() == 598
    assert 0.0 < upper_bound(1, 100) < 0.05


def test_guard_hands_the_unseen_product_to_the_timer(analysis):
    g20 = analysis["gates"]["v2.0"]
    c = g20["sites"].set_index("site").loc["C"]
    assert c["early_raw"] == 135 and c["early_cand"] == 0 and c["abstained"] == 135
    assert g20["fleet"]["release"].startswith("Partial")
    nectar = g20["products"].query("site == 'C' and product == 'Mango nectar'").iloc[0]
    assert nectar["status"].startswith("Stays on the timer")


def test_v21_is_eligible_with_a_fleet_bound_one_site_alone_could_not_reach(analysis):
    g21 = analysis["gates"]["v2.1"]
    assert g21["sites"]["passes"].all() and (g21["sites"]["early_cand"] == 0).all()
    assert g21["fleet"]["release"] == "Eligible for the canary"
    assert g21["fleet"]["upper"] <= C.EARLY_LIMIT < upper_bound(0, 252)


def test_a_product_handed_to_the_timer_is_judged_by_safety_not_savings(fleet):
    g = analyze(inject(fleet, "A", "product", 140))["gates"]["v2.1"]["sites"].set_index("site").loc["A"]
    assert g["verdict"] == "Pass; Chocolate milk stays on the timer" and g["early_cand"] == 0
