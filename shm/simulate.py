"""Simulated CIP fleet: four sites, 26 weeks, two cleaning cycles a day, three steps per cycle.

Physics: each step washes residue out of the line,
    c(t) = c0 * [(1 - w) * exp(-t / tau) + w * exp(-t / (k * tau))]
where tau is pipe volume over flow and the small slow term w is residue held in dead legs and gaskets.
A caustic wash colder than its controller band washes out more slowly.
Sensor: the inline sensor reports gain * c + zero + noise. "gain" is its response to the product
(1.0 for products calibrated at go-live) and "zero" creeps up when the optical window fouls.
Plant telemetry: flow, temperature and conductivity for every step. Conductivity tracks the caustic,
so it rises in the wash and falls on the same washout curve in the final rinse.
Ground truth: a step is clean once c drops below the clean threshold. In production that comes from
lab swabs and full-length validation runs; the simulation simply knows it.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd

from . import config as C
from .models import early_fit, legacy_decision

_FINE_MIN = np.arange(0, 45 * 60 + 1) / 60.0  # 1-second grid for exact clean times


def day_to_date(day: int):
    return C.START_DATE + timedelta(days=int(day))


def flow_factor(site: str, t_day: float, sites: dict | None = None) -> float:
    ev = (sites or C.SITES)[site].get("flow_drop")
    if not ev or t_day <= ev["start_day"]:
        return 1.0
    frac = min(1.0, (t_day - ev["start_day"]) / (ev["end_day"] - ev["start_day"]))
    return 1.0 - frac * (1.0 - ev["to"])


def sensor_zero(site: str, t_day: float, sites: dict | None = None) -> float:
    ev = (sites or C.SITES)[site].get("sensor_drift")
    if not ev or t_day <= ev["start_day"]:
        return 0.0
    return ev["per_day"] * (t_day - ev["start_day"])


def residue(t, c0: float, tau: float, tail: float):
    return c0 * ((1.0 - tail) * np.exp(-t / tau) + tail * np.exp(-t / (C.TAIL_SLOWDOWN * tau)))


def clean_time(c0: float, tau: float, tail: float) -> float:
    below = residue(_FINE_MIN, c0, tau, tail) < C.CLEAN_THRESHOLD
    i = int(np.argmax(below))
    return float(_FINE_MIN[i]) if below[i] else float(_FINE_MIN[-1])


def _mode(site: str, product: str, day: int, sites: dict | None = None) -> str:
    rule = (sites or C.SITES)[site].get("fixed_recipe")
    return "fixed" if rule and product == rule["product"] and day >= rule["from_day"] else "v1"


def generate_cycle(site: str, day: int, slot: int, seed: int, sites: dict | None = None):
    """One cleaning cycle: context plus full traces per step. Deterministic for a given seed."""
    cfg = (sites or C.SITES)[site]
    r = np.random.default_rng(seed)
    tr = np.random.default_rng([seed, 1])  # telemetry stream, separate so the core simulation is unchanged
    t_day = day + slot / C.CYCLES_PER_DAY
    prods = [p for p in cfg["products"] if day >= p.get("from_day", 0)]
    w = np.array([p.get("weight", 1.0) for p in prods], dtype=float)
    prod = prods[int(r.choice(len(prods), p=w / w.sum()))]
    ff = flow_factor(site, t_day, sites)
    zero = sensor_zero(site, t_day, sites)
    noise_sd = C.NOISE_SD * (1.0 + cfg.get("sensor_drift", {}).get("noise_gain", 0.0) * zero)
    ks = zero + r.normal(0.0, noise_sd, C.KNOWN_STATE_SAMPLES)
    cycle = {
        "site": site,
        "day": day,
        "slot": slot,
        "seed": seed,
        "product": prod["name"],
        "signature": prod["signature"] + r.normal(0.0, 0.04),
        "flow_m3h": C.NOMINAL_FLOW_M3H * ff + r.normal(0.0, 0.25),
        "known_state": float(ks.mean()),
        "ks_sd": float(ks.std(ddof=1)),
        "true_zero": zero,
        "true_gain": prod["gain"],
        "flow_factor": ff,
        "mode": _mode(site, prod["name"], day, sites),
    }
    temp_offset = {ph: float(tr.normal(0.0, 0.4)) for ph in C.PHASES}
    steps = []
    for ph in C.PHASES:
        tau = C.TAU_MIN[ph] / ff * float(np.exp(r.normal(0.0, 0.08)))
        c0 = C.C0[ph] * prod["soil"] * float(np.exp(r.normal(0.0, 0.18)))
        tail = float(r.uniform(0.0, C.TAIL_MAX))
        steady = C.TEMP_SET[ph] + temp_offset[ph]
        heater = cfg.get("heater_fault")
        if ph == "caustic_wash" and heater and t_day >= heater["start_day"]:
            steady -= heater["drop"]
        if ph == "caustic_wash":
            tau *= float(np.exp(C.TEMP_EFFECT * max(0.0, C.TEMP_SET[ph] - steady - C.TEMP_BAND)))
        fixed = C.FIXED_MIN[ph]
        t = np.arange(0.0, fixed * 60.0 + 1e-9, C.DT_S) / 60.0
        c = residue(t, c0, tau, tail)
        y = prod["gain"] * c + zero + r.normal(0.0, noise_sd, t.size)
        flow = cycle["flow_m3h"] * (1.0 - np.exp(-t / 0.15)) + tr.normal(0.0, 0.2, t.size)
        temp = steady + (C.TEMP_START[ph] - steady) * np.exp(-t / 0.8) + tr.normal(0.0, 0.3, t.size)
        if ph == "caustic_wash":
            cond = C.COND_CAUSTIC * (1.0 - np.exp(-t / 0.6))
        elif ph == "pre_rinse":
            cond = C.COND_WATER + C.COND_SOIL * prod["soil"] * c / c0
        else:
            cond = C.COND_WATER + C.COND_CAUSTIC * c / c0
        cond = cond * (1.0 + tr.normal(0.0, 0.01, t.size))
        steps.append(
            {
                "phase": ph,
                "tau": tau,
                "c0": c0,
                "tail": tail,
                "fixed_min": fixed,
                "t_true": clean_time(c0, tau, tail),
                "t": t,
                "c": c,
                "y": y,
                "flow": flow,
                "temp": temp,
                "cond": cond,
            }
        )
        if ph == "caustic_wash":
            cycle["caustic_temp"] = float(temp[t >= 2.0].mean())
    return cycle, steps


def _site_rows(site: str, plan: list, sites: dict | None) -> tuple[list, list]:
    """Simulate one site's cycles. plan: (cycle_id, day, slot, seed) for each cycle."""
    cycles, steps = [], []
    for cid, day, slot, seed in plan:
        cyc, phs = generate_cycle(site, int(day), int(slot), int(seed), sites)
        cyc["cycle_id"] = int(cid)
        cycles.append(cyc)
        for p in phs:
            log_y0, tau_fit = early_fit(p["t"], p["y"], cyc["known_state"])
            steps.append(
                {
                    "cycle_id": int(cid),
                    "site": site,
                    "day": int(day),
                    "phase": p["phase"],
                    "product": cyc["product"],
                    "signature": cyc["signature"],
                    "mode": cyc["mode"],
                    "flow_m3h": cyc["flow_m3h"],
                    "fixed_min": p["fixed_min"],
                    "t_true": p["t_true"],
                    "tau": p["tau"],
                    "c0": p["c0"],
                    "log_y0": log_y0,
                    "tau_fit": tau_fit,
                    "v1_min": legacy_decision(p["t"], p["y"], p["fixed_min"]),
                }
            )
    return cycles, steps


def _frames(cycles: list, steps: list) -> tuple[pd.DataFrame, pd.DataFrame]:
    cyc_df, step_df = pd.DataFrame(cycles), pd.DataFrame(steps)
    for df in (cyc_df, step_df):
        df["week"] = df["day"] // 7 + 1
        df["date"] = pd.Timestamp(C.START_DATE) + pd.to_timedelta(df["day"], unit="D")
    return cyc_df, step_df


def simulate(seed: int = C.SEED, sites: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every cycle and every step, with the v1 call and the features v2 needs (traces are not kept)."""
    sites = sites or C.SITES
    rng = np.random.default_rng(seed)
    cycles, steps, cid = [], [], 0
    for site in sites:
        plan = []
        for day in range(C.N_WEEKS * 7):
            for slot in range(C.CYCLES_PER_DAY):
                plan.append((cid, day, slot, int(rng.integers(0, 2**31 - 1))))
                cid += 1
        c, s = _site_rows(site, plan, sites)
        cycles += c
        steps += s
    return _frames(cycles, steps)


def resimulate_site(cycles: pd.DataFrame, site: str, sites: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Re-run one site on the same random seeds, under a different scenario."""
    plan = list(cycles.loc[cycles["site"] == site, ["cycle_id", "day", "slot", "seed"]].itertuples(index=False, name=None))
    return _frames(*_site_rows(site, plan, sites))
