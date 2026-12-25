"""Site handover: what deployment and applications engineering pass over, the signals behind every check and where they
come from, the validation record, and the questions to settle with the plant engineer.

The questions are generated from the data, so each conversation starts from what the monitor actually saw.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from . import config as C
from .brief import date_y
from .renewal import renewal_plan
from .simulate import day_to_date
from .triage import fdate, usd

ROLES = [
    ("Plant manager", "Business case and renewal sign-off"),
    ("Process engineer", "Recipes, products and anything that changes what normal looks like"),
    ("QA lead", "Acceptance criteria and validation swabs"),
    ("Maintenance lead", "The CIP pump, the caustic heater and access to the sensor at shutdowns"),
]
STANDING = [
    "What does a clean line mean for QA here: which swabs, which limits, and who signs off?",
    "Who owns CIP recipe changes, and how will we hear about one before it happens?",
    "When are the planned shutdowns this quarter?",
]


def _new_product(cfg: dict) -> str | None:
    return next((p["name"] for p in cfg["products"] if "from_day" in p), None)


def _last(analysis: dict, site: str) -> pd.Series:
    g = analysis["day"][analysis["day"]["site"] == site].set_index("day")
    return g.loc[C.AS_OF_DAY]


def process_profile(analysis: dict, fleet: Any, site: str) -> list[tuple[str, str]]:
    cfg, case, costs = fleet.sites[site], analysis["case"][site], analysis["costs"]
    recipe = ", ".join(f"{C.PHASE_LABEL[p].lower()} {C.FIXED_MIN[p]:.0f} min at {C.TEMP_SET[p]:.0f}°C" for p in C.PHASES)
    products = ", ".join(p["name"] + (f" (since {fdate(day_to_date(p['from_day']))})" if "from_day" in p else "") for p in cfg["products"])
    ships = bool(analysis["gates"]["v2.1"]["sites"].set_index("site").loc[site, "passes"])
    return [
        ("Covered circuit", f"{cfg['circuit']} (1 of {cfg['circuits']} CIP circuits)"),
        ("Cleaning recipe", recipe[:1].upper() + recipe[1:]),
        ("Cleans", f"{C.CYCLES_PER_DAY} a day"),
        ("Products", products),
        ("Rinse flow", f"{C.NOMINAL_FLOW_M3H:.0f} m³ per hour at full speed"),
        ("Sensor", f"Laminar spectral sensor on the CIP return line, installed {date_y(day_to_date(0))}"),
        ("A clean line means", f"Residue index under {C.CLEAN_THRESHOLD:.1f}, confirmed against the plant's own swab acceptance criteria"),
        (
            "Model in production",
            "v1 edge rule since go-live" + ("; v2.1 passed the upgrade gate and is ready for a trial" if ships else ""),
        ),
        ("Business case", f"{usd(case)} a week, set at go-live"),
        (
            "Valued at",
            f"line time ${costs['line_usd_per_min']:,.2f} a minute, water and effluent ${costs['water_usd_per_m3']:,.2f} per m³, "
            f"caustic and heat ${costs['caustic_usd_per_min']:,.2f} a minute",
        ),
    ]


def validation_record(analysis: dict, fleet: Any, site: str) -> list[dict]:
    """Per product: scheduled swabs every few weeks from its first run, each passing only if that clean was actually clean,
    and when the next one is due. A fix, a trial or a safety issue brings the next swab forward."""
    t, cfg = analysis["triage"][site], fleet.sites[site]
    cycles = fleet.cycles[fleet.cycles["site"] == site].sort_values(["day", "slot"])
    sd = fleet.dec[fleet.dec["site"] == site]
    plan = renewal_plan(site, t, analysis["day"])
    phases = {p["phase"]: p for p in (plan or {}).get("phases", [])}
    new = _new_product(cfg)
    as_of = day_to_date(C.AS_OF_DAY)
    rows = []
    for prod in cycles["product"].drop_duplicates():
        pc = cycles[cycles["product"] == prod]
        start = int(pc["day"].min())
        events = []
        for d in range(start, C.AS_OF_DAY + 1, C.VALIDATION_DAYS):
            hit = pc[pc["day"] >= d].head(1)
            if hit.empty:
                continue
            steps = sd[sd["cycle_id"] == int(hit["cycle_id"].iat[0])]
            events.append((int(hit["day"].iat[0]), bool((steps["baseline_min"] >= steps["t_true"]).all())))
        last_day, last_ok = events[-1]
        fails = [d for d, ok in events if not ok]
        due: date = day_to_date(start + C.VALIDATION_DAYS * (len(range(start, C.AS_OF_DAY + 1, C.VALIDATION_DAYS))))
        why = f"Every {C.VALIDATION_DAYS // 7} weeks"
        if t["cause"] == "sensor":
            shut = cfg.get("next_shutdown")
            due, why = (
                (shut + timedelta(days=1), "After the sensor window is cleaned")
                if shut
                else (as_of + timedelta(days=3), "After the sensor window is cleaned")
            )
        elif t["cause"] in ("plant", "heating") and "Verify" in phases:
            due, why = phases["Verify"]["start"], "After the maintenance fix"
        elif t["cause"] == "inputs" and prod == new and "Trial" in phases:
            due, why = phases["Trial"]["start"], f"After each {prod} clean during the v2.1 trial"
        elif t["cause"] == "safety" and prod == new:
            due, why = as_of + timedelta(days=1), "On the next clean"
        rows.append(
            {
                "product": prod,
                "since": day_to_date(start),
                "swabs": len(events),
                "failed": [day_to_date(d) for d in fails],
                "last": day_to_date(last_day),
                "last_ok": last_ok,
                "steps_since": int(((sd["product"] == prod) & (sd["day"] > last_day)).sum()),
                "due": due,
                "why": why,
            }
        )
    return rows


def signal_map(analysis: dict, fleet: Any, site: str) -> list[dict]:
    """Every signal behind a check or the model: where it comes from, how often, what it's for, and how it reads today."""
    tag, last = fleet.sites[site]["tag"], _last(analysis, site)
    due = min(r["due"] for r in validation_record(analysis, fleet, site))

    def row(signal: str, suffix: str, source: str, every: str, used: str, status: str = "Normal") -> dict:
        return {
            "signal": signal,
            "tag": f"{tag}.{suffix}" if suffix else "QA swab log",
            "source": source,
            "every": every,
            "used_for": used,
            "status": status,
            "abnormal": status not in ("Normal",) and not status.startswith("Next"),
        }

    return [
        row(
            "Residue index",
            "LMNR.RESIDUE",
            "Laminar spectral sensor",
            "5 s",
            "Endpoint calls; the sensor-zero check on fresh water",
            "Zero drifting" if float(last["ks_3d"]) > C.KNOWN_STATE_LIMIT else "Normal",
        ),
        row(
            "Spectral signature",
            "LMNR.SIGNATURE",
            "Laminar spectral sensor",
            "Each cycle",
            "Product identity; the unfamiliar-product check and the guard",
            "Unfamiliar product" if float(last["novel_7d"]) > C.NOVEL_LIMIT else "Normal",
        ),
        row(
            "CIP supply flow",
            "FLOW_M3H",
            "PLC, through the plant historian",
            "5 s",
            "Washout speed; the pump check",
            "Low" if float(last["flow_14d"]) < C.FLOW_LIMIT else "Normal",
        ),
        row(
            "Caustic temperature",
            "TEMP_C",
            "PLC, through the plant historian",
            "5 s",
            "The heater check",
            "Below setpoint" if float(last["temp_14d"]) < C.TEMP_LIMIT else "Normal",
        ),
        row("Conductivity", "COND_MSCM", "PLC, through the plant historian", "5 s", "Confirms each step and the caustic washout"),
        row("Step number", "STEP_ID", "PLC", "On change", "Splits each cycle into steps"),
        row("Recipe and product", "RECIPE_ID", "PLC or MES", "Each cycle", "The timer recipe each clean is compared with in the ledger"),
        row(
            "Validation swabs",
            "",
            "Plant QA, from the lab system",
            "Each swab",
            "Ground truth for early calls and the upgrade gate",
            f"Next due {fdate(due)}",
        ),
    ]


def plant_questions(analysis: dict, fleet: Any, site: str) -> list[str]:
    """What to settle with the plant engineer, written from what the monitor saw."""
    t = analysis["triage"][site]
    f, last = t["facts"], _last(analysis, site)
    flagged = fdate(day_to_date(t["detected"])) if t["detected"] is not None else ""
    if t["cause"] == "sensor":
        return [
            f"When was the sensor window last cleaned or inspected? Its zero reading has climbed since {f['alert_date']} and now reads "
            f"{float(last['ks_3d']):.2f}.",
            f"Did anything change around {f['alert_date']} that could coat the window, such as a new detergent, a higher-protein product "
            "or a different water supply?",
            f"Can we open the line at the {f['shutdown']} shutdown to clean the window, and who from maintenance should be there?",
        ]
    if t["cause"] == "inputs":
        return [
            f"Does {f['product']} run on the same circuit and recipe as your other products, or does it need its own?",
            f"Is {f['product']} here to stay, and are more launches planned? Each new product needs validated runs before the model takes it over.",
            f"Can QA take a swab after each {f['product']} clean during the two-week v2.1 trial?",
        ]
    if t["cause"] == "plant":
        return [
            f"Has the CIP supply pump been serviced recently? Flow is down {f['flow_down']} and was flagged on {flagged}.",
            "Were any valves, spray devices or strainers changed in the CIP loop?",
            f"Is QA comfortable with the timer recipe's margin? The slowest {f['worst_phase']} needed {f['worst_min']} of its {f['timer_min']} minutes.",
        ]
    if t["cause"] == "heating":
        return [
            f"Has the caustic heater or its controller been serviced lately? The wash has averaged {f['temp']} against a {f['setpoint']} "
            f"setpoint since {flagged}.",
            "When was the temperature probe last calibrated? We'd like to rule out a reading error.",
            "Can maintenance check the heater before the next production week?",
        ]
    if t["cause"] == "safety":
        return [
            f"Can {f['product']} move to the timer recipe today, and can QA swab its next clean?",
            f"Does {f['product']} run on its own recipe, and what's different about it from your other products?",
            "Are other launches planned? Each new product needs validated runs before the model takes it over.",
        ]
    open_circuits = int(fleet.sites[site]["circuits"]) - 1
    return [
        "Any recipe, product or equipment changes planned for next quarter? Each one changes what normal looks like.",
        f"Which of the other {open_circuits} CIP circuits matters most to production? That's where we'd extend first.",
        f"Is QA happy with the {C.VALIDATION_DAYS // 7}-week validation schedule?",
    ]


def handover(analysis: dict, fleet: Any, site: str) -> dict:
    return {
        "questions": plant_questions(analysis, fleet, site),
        "standing": STANDING,
        "profile": process_profile(analysis, fleet, site),
        "signals": signal_map(analysis, fleet, site),
        "validation": validation_record(analysis, fleet, site),
        "roles": ROLES,
    }
