"""Build the simulated fleet once, analyze it at any cost assumptions, and inject a fault at one site."""

from __future__ import annotations

import copy
from dataclasses import dataclass

import pandas as pd

from . import config as C
from .gate import run_gate
from .models import EndpointModel, train_endpoint_model
from .monitor import add_decisions, business_case, daily, references, weekly
from .simulate import resimulate_site, simulate
from .triage import triage


@dataclass
class Fleet:
    cycles: pd.DataFrame
    dec: pd.DataFrame
    models: dict[str, EndpointModel]
    refs: dict
    sites: dict
    scenario: tuple | None = None


def build_fleet(seed: int = C.SEED) -> Fleet:
    cycles, steps = simulate(seed)
    models = {name: train_endpoint_model(name, steps, cfg["fit_weeks"], cfg["calib_weeks"]) for name, cfg in C.MODELS.items()}
    dec = add_decisions(steps, models)
    return Fleet(cycles, dec, models, references(cycles, dec), C.SITES)


def scenario_sites(base_sites: dict, site: str, fault: str, start_day: int) -> dict:
    """The site's own scripted issue is switched off and one fault is added, so the fault is seen on its own."""
    sites = copy.deepcopy(base_sites)
    cfg = sites[site]
    for key in ("sensor_drift", "flow_drop", "fixed_recipe", "heater_fault"):
        cfg.pop(key, None)
    cfg["products"] = [p for p in cfg["products"] if "from_day" not in p]
    if fault == "sensor":
        cfg["sensor_drift"] = {"start_day": start_day, "per_day": 0.02, "noise_gain": 0.6}
    elif fault == "product":
        cfg["products"].append(
            {"name": C.NEW_PRODUCT[site], "soil": 1.05, "signature": 1.80, "gain": 0.45, "from_day": start_day, "weight": 1.5}
        )
    elif fault == "pump":
        cfg["flow_drop"] = {"start_day": start_day, "end_day": start_day + 10, "to": 0.85}
    elif fault == "heater":
        cfg["heater_fault"] = {"start_day": start_day, "drop": C.HEATER_DROP}
    else:
        raise ValueError(fault)
    return sites


def inject(base: Fleet, site: str, fault: str, start_day: int) -> Fleet:
    """Re-simulate one site with a fault, keeping the models built before it started."""
    if not C.FAULT_DAYS[0] <= start_day <= C.FAULT_DAYS[1]:
        raise ValueError("faults start after both models were built")
    sites = scenario_sites(base.sites, site, fault, start_day)
    cyc_s, steps_s = resimulate_site(base.cycles, site, sites)
    cycles = pd.concat([base.cycles[base.cycles["site"] != site], cyc_s]).sort_values("cycle_id", kind="stable").reset_index(drop=True)
    dec = pd.concat([base.dec[base.dec["site"] != site], add_decisions(steps_s, base.models)])
    dec = dec.sort_values("cycle_id", kind="stable").reset_index(drop=True)
    return Fleet(cycles, dec, base.models, references(cycles, dec), sites, (site, fault, start_day))


def analyze(fleet: Fleet, costs: dict | None = None) -> dict:
    costs = costs or C.COSTS
    day = daily(fleet.cycles, fleet.dec, costs, fleet.refs)
    case = business_case(day)
    gates = {name: run_gate(fleet.dec, costs, name) for name in fleet.models}
    return {"day": day, "week": weekly(day, case), "case": case, "gates": gates, "triage": triage(fleet, day, case, gates), "costs": costs}
