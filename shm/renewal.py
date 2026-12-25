"""Renewal plans: for a site with an open issue, dated phases with an owner and a finish line each,
plus what the issue has cost against the business case so far."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd

from . import config as C
from .simulate import day_to_date


def cost_to_date(day: pd.DataFrame, site: str, case_week: float, from_day: int) -> float:
    g = day[(day["site"] == site) & day["day"].between(from_day, C.AS_OF_DAY)]
    return float((case_week / 7.0 - g["usd"]).clip(lower=0.0).sum())


def renewal_plan(site: str, t: dict, day: pd.DataFrame) -> dict | None:
    cause = t["cause"]
    if cause not in ("safety", "sensor", "inputs", "heating", "plant"):
        return None
    cfg, f = C.SITES[site], t["facts"]
    as_of, renewal = day_to_date(C.AS_OF_DAY), cfg["renewal"]
    start = as_of + timedelta(days=1)
    d = timedelta(days=1)
    if cause == "safety":
        since = t["first"]["safety"]
        product = f["product"]
        phases = [
            (
                "Make safe",
                start,
                start,
                f"Move {product} to the timer recipe and take a validation swab on the next {product} clean.",
                "Technical Customer Success, with plant QA",
                "Plant confirms the change and the swab passes",
            ),
            (
                "Collect data",
                start + d,
                start + 21 * d,
                f"Run {product} on the timer with validation runs, building the data to train on.",
                "Technical Customer Success",
                f"Three weeks of validated {product} runs",
            ),
            (
                "Retrain and gate",
                start + 22 * d,
                start + 42 * d,
                f"Retrain v2 with {product}, replay it through the gate, then a two-week trial on one line.",
                "Laminar data science, with Technical Customer Success",
                "Passes the gate and the trial",
            ),
        ]
        prove = "Send the safety review and the savings statement: what happened, what changed, and the savings recovered."
        renew = "Review results with the plant manager and QA, and agree how new products get validated before launch."
    elif cause == "heating":
        since = t["first"]["heating"]
        phases = [
            (
                "Fix",
                start,
                start + 13 * d,
                "Plant maintenance checks the caustic heater and its control loop. We share the temperature and washout trend as evidence.",
                "Plant maintenance, with Technical Customer Success",
                f"Caustic back within {C.TEMP_BAND:.0f}°C of setpoint",
            ),
            (
                "Verify",
                start + 14 * d,
                start + 27 * d,
                "Confirm the caustic step washes out at its normal speed and savings recover.",
                "Technical Customer Success",
                "Two weeks at the business case",
            ),
        ]
        prove = "Send the monthly savings statement, showing the heater fix and what it restored."
        renew = "Review results with the plant manager and finance. Offer temperature alerts as part of the next term."
    elif cause == "sensor":
        fix_end = cfg.get("next_shutdown", start + 2 * d)
        since = t["first"]["sensor"]
        phases = [
            (
                "Fix",
                start,
                fix_end,
                "Clean the sensor window at the shutdown, confirm fresh water reads 0.00 again, and check the window for scratches.",
                "Laminar field engineer, with plant maintenance",
                "Fresh water reads under 0.05",
            ),
            (
                "Verify",
                fix_end + d,
                fix_end + 14 * d,
                "Watch savings, early calls and the sensor zero every day, and take a validation swab on each product.",
                "Technical Customer Success",
                "Two weeks at the business case, no early calls",
            ),
        ]
        prove = "Send the savings statement: what the fouling cost, what the fix restored, and the safety record. Start the v2.1 trial on one line."
        renew = (
            "Review results with the plant manager and finance. Agree the next step: v2.1 on every line, with fouling alerts as standard."
        )
    elif cause == "inputs":
        since = t["detected"]
        product = f["product"]
        phases = [
            (
                "Trial",
                start,
                start + 13 * d,
                f"Run v2.1 for {product} on one line, with a validation swab after each {product} clean.",
                "Technical Customer Success, with plant QA",
                "Two weeks with no early calls and every swab passing",
            ),
            (
                "Expand",
                start + 14 * d,
                start + 27 * d,
                f"Move {product} to v2.1 on every line, and keep watching early calls and guard abstentions.",
                "Technical Customer Success",
                "Savings back at the business case",
            ),
        ]
        prove = "Send the monthly savings statement, including the savings recovered on the new product."
        renew = "Review results with the plant manager and finance, and agree on the next product to bring under v2.1."
    else:
        since = t["first"]["plant"]
        phases = [
            (
                "Fix",
                start,
                start + 13 * d,
                "Plant maintenance checks the CIP supply pump. We share the flow and washout trend as evidence.",
                "Plant maintenance, with Technical Customer Success",
                "Flow back within 3% of normal",
            ),
            (
                "Verify",
                start + 14 * d,
                start + 27 * d,
                "Confirm washout speed is back to normal and savings recover.",
                "Technical Customer Success",
                "Two weeks at the business case",
            ),
        ]
        prove = "Send the monthly savings statement, showing the pump fix and what it restored."
        renew = "Review results with the plant manager and finance. Offer flow alerts as part of the next term."
    last_end = phases[-1][2]
    renew_start = min(renewal, max(last_end + d, renewal - 13 * d))
    if renew_start - d > last_end:
        phases.append(
            (
                "Prove value",
                last_end + d,
                renew_start - d,
                prove,
                "Technical Customer Success and the account manager",
                "Plant manager signs off the statement",
            )
        )
    phases.append(("Renew", renew_start, renewal, renew, "Account manager, with Technical Customer Success", "Renewal signed"))
    return {
        "phases": [{"phase": p, "start": a, "end": b, "what": w, "owner": o, "done": done} for p, a, b, w, o, done in phases],
        "cost": cost_to_date(day, site, t["case_week"], since),
        "since": day_to_date(since),
        "renewal": renewal,
        "days": t["renewal_days"],
    }
