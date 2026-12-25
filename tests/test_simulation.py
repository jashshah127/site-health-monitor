from shm import config as C
from shm.simulate import resimulate_site


def test_resimulating_a_site_on_its_own_config_reproduces_it_exactly(fleet):
    cyc, steps = resimulate_site(fleet.cycles, "A", C.SITES)
    base = fleet.cycles[fleet.cycles["site"] == "A"].reset_index(drop=True)
    assert cyc["signature"].equals(base["signature"]) and cyc["flow_m3h"].equals(base["flow_m3h"])
    assert steps["v1_min"].equals(fleet.dec[fleet.dec["site"] == "A"]["v1_min"].reset_index(drop=True))


def test_v1_fails_safe_under_sensor_drift_and_low_flow(fleet):
    for site in ("B", "D"):
        x = fleet.dec[fleet.dec["site"] == site]
        assert (x["baseline_min"] < x["t_true"]).sum() == 0


def test_models_never_run_a_step_longer_than_the_timer(fleet):
    for name in C.MODELS:
        assert (fleet.dec[f"{name}_min"] <= fleet.dec["fixed_min"] + 1e-9).all()
