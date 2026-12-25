"""Savings bridges: from the business case to what was delivered, so "where did the money go?" has an answer."""

from __future__ import annotations

from . import config as C
from .monitor import round_to_total
from .simulate import day_to_date
from .triage import fdate

SHORT = {"sensor": "sensor drift", "inputs": "new product", "plant": "low flow", "heating": "cold caustic", "safety": "early calls"}
DRIVER = {
    "sensor": "sensor drift",
    "inputs": "new product on the timer",
    "plant": "low CIP flow",
    "heating": "cold caustic wash",
    "safety": "early calls",
}


def fleet_bridge(analysis: dict, weeks: int = 4) -> dict:
    """Target to actual over the last few weeks: one step per site, its gap to its own business case, labeled with its diagnosis."""
    day, case, tri = analysis["day"], analysis["case"], analysis["triage"]
    recent = day[day["day"] > C.AS_OF_DAY - 7 * weeks]
    sites = list(C.SITES)
    actual = round_to_total([recent.loc[recent["site"] == s, "usd"].sum() for s in sites])
    target = [round(weeks * case[s]) for s in sites]
    steps = []
    for s, a, tg in zip(sites, actual, target, strict=True):
        cause, gap = tri[s]["cause"], a - tg
        what = DRIVER.get(cause) or ("over target" if gap >= 0 else "under target")
        short = SHORT.get(cause) or ("over target" if gap >= 0 else "under target")
        steps.append(
            {"site": s, "cause": cause, "label": f"{C.SITES[s]['name']}: {what}", "short": f"{C.SITES[s]['name']}\n{short}", "value": gap}
        )
    steps.sort(key=lambda x: (x["value"] >= 0, x["value"] if x["value"] < 0 else -x["value"]))
    return {"target": sum(target), "actual": sum(actual), "steps": steps, "weeks": weeks}


def site_bridge(analysis: dict, site: str) -> dict:
    """One site since go-live: business case, how it ran before its issue, what the issue has cost, what was delivered."""
    day, case, t = analysis["day"], analysis["case"][site], analysis["triage"][site]
    g = day[day["site"] == site]
    target, actual = round(case * C.N_WEEKS), round(float(g["usd"].sum()))
    since = t["detected"]
    if since is None:
        gap = actual - target
        label = "Ahead of plan" if gap >= 0 else "Behind plan"
        steps = [{"label": label, "short": label, "value": gap, "cause": "healthy"}]
    else:
        pre = g[g["day"] < since]
        pre_gap = round(float(pre["usd"].sum()) - case / 7 * len(pre))
        when = fdate(day_to_date(since))
        steps = [
            {
                "label": f"{'Ahead of' if pre_gap >= 0 else 'Behind'} plan before {when}",
                "short": f"{'Ahead of' if pre_gap >= 0 else 'Behind'} plan\nbefore {when}",
                "value": pre_gap,
                "cause": "healthy",
            },
            {
                "label": f"{_sentence(DRIVER[t['cause']])} since {when}",
                "short": f"{_sentence(SHORT[t['cause']])}\nsince {when}",
                "value": (actual - target) - pre_gap,
                "cause": t["cause"],
            },
        ]
    return {"target": target, "actual": actual, "steps": steps, "since": since}


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]
