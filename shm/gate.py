"""Upgrade gate: replay a candidate model against what production actually did, in shadow mode.

The candidate decides every step of the last six weeks with its unfamiliar-product guard on, next to
what production did. Rules:
  Safety, per site    early calls on the steps it decided: at most 0.5%
  Safety, fleet       one-sided 95% upper bound on the early-call rate, pooled over every step it
                      decided: at most 0.5%. Zero early calls in one site's 252 steps still allows a true
                      rate of about 1.2%, so a single site can't prove safety on its own; it needs about
                      600 clean steps, which is what the canary keeps counting.
  Savings, per site   as well or better than today: the 95% bootstrap interval of the per-clean
                      difference must stay above -2% of today's savings (non-inferiority). Products the
                      model hands to the timer run on the timer either way, so they count as no change
  New products        products the guard abstains on are never approved; they stay on the timer recipe
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import config as C
from .monitor import money


def binom_cdf(k: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0 if k < n else 1.0
    lp, lq = math.log(p), math.log1p(-p)
    terms = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq for i in range(k + 1)]
    top = max(terms)
    return min(1.0, math.exp(top) * sum(math.exp(x - top) for x in terms))


def upper_bound(k: int, n: int, conf: float = 0.95) -> float:
    """Exact one-sided upper confidence bound on a rate, from k events in n trials."""
    if n == 0:
        return 1.0
    if k == 0:
        return 1.0 - (1.0 - conf) ** (1.0 / n)
    lo, hi = k / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if binom_cdf(k, n, mid) > 1.0 - conf else (lo, mid)
    return hi


def steps_to_prove(limit: float = C.EARLY_LIMIT, conf: float = 0.95) -> int:
    """Clean steps with zero early calls needed before the upper bound drops under the limit."""
    return math.ceil(math.log(1.0 - conf) / math.log(1.0 - limit))


def run_gate(dec: pd.DataFrame, costs: dict, candidate: str, weeks: tuple = C.REPLAY_WEEKS, n_boot: int = 4000, seed: int = 3) -> dict:
    rng = np.random.default_rng(seed)
    col, raw, ab = f"{candidate}_min", f"{candidate}_raw_min", f"{candidate}_abstain"
    d = dec[dec["week"].between(*weeks)].copy()
    d["base_usd"] = money(d, "baseline_min", costs)
    d["cand_usd"] = money(d, col, costs)
    d["base_saved"] = d["fixed_min"] - d["baseline_min"]
    d["cand_saved"] = d["fixed_min"] - d[col]
    d["base_early"] = d["baseline_min"] < d["t_true"]
    d["cand_early"] = d[col] < d["t_true"]
    d["raw_early"] = d[raw] < d["t_true"]
    d["decided"] = ~d[ab]
    # A product the model hands to the timer runs on the timer either way, so it's judged by safety, not savings
    d.loc[~d["decided"], ["base_usd", "cand_usd", "base_saved", "cand_saved"]] = 0.0
    n_weeks = weeks[1] - weeks[0] + 1

    prows = []
    for (s, prod), g in d.groupby(["site", "product"], sort=False):
        n, n_dec, k = len(g), int(g["decided"].sum()), int((g["cand_early"] & g["decided"]).sum())
        if n_dec < 0.5 * n:
            status = "Stays on the timer: new to this model"
        elif k / n_dec <= C.EARLY_LIMIT:
            status = "Approved"
        else:
            status = f"Blocked: {k} early calls"
        prows.append(
            {
                "site": s,
                "product": prod,
                "steps": n,
                "abstained": n - n_dec,
                "decided": n_dec,
                "early": k,
                "early_raw": int(g["raw_early"].sum()),
                "early_rate_hi": upper_bound(k, n_dec),
                "status": status,
            }
        )
    products = pd.DataFrame(prows)

    rows = []
    for s in C.SITES:
        g = d[d["site"] == s]
        cyc = g.groupby("cycle_id")[["base_usd", "cand_usd", "base_saved", "cand_saved"]].sum()
        diff = (cyc["cand_usd"] - cyc["base_usd"]).to_numpy()
        boot = rng.choice(diff, size=(n_boot, diff.size), replace=True).mean(axis=1)
        lo, hi = np.percentile(boot, [2.5, 97.5])
        per_week = len(cyc) / n_weeks
        n, n_dec = len(g), int(g["decided"].sum())
        kc = int((g["cand_early"] & g["decided"]).sum())
        base_mean = float(cyc["base_usd"].mean())
        new = products.loc[(products["site"] == s) & products["status"].str.startswith("Stays"), "product"].tolist()
        safety_ok = (kc / n_dec if n_dec else 0.0) <= C.EARLY_LIMIT
        savings_ok = lo >= -C.NONINF_MARGIN * base_mean
        if safety_ok and savings_ok:
            verdict = "Pass" if not new else f"Pass; {', '.join(new)} stays on the timer"
        elif not safety_ok:
            verdict = f"Blocked: {kc} early calls in {n_dec} steps"
        else:
            verdict = "Blocked: saves less than today"
        rows.append(
            {
                "site": s,
                "decisions": n,
                "decided": n_dec,
                "abstained": n - n_dec,
                "early_base": int(g["base_early"].sum()),
                "early_cand": kc,
                "early_raw": int(g["raw_early"].sum()),
                "early_rate": kc / n_dec if n_dec else 0.0,
                "early_rate_hi": upper_bound(kc, n_dec),
                "new_products": new,
                "mins_base": float(cyc["base_saved"].mean()),
                "mins_cand": float(cyc["cand_saved"].mean()),
                "usd_week_base": float(cyc["base_usd"].sum()) / n_weeks,
                "usd_week_cand": float(cyc["cand_usd"].sum()) / n_weeks,
                "diff_week": float(diff.mean()) * per_week,
                "diff_week_lo": float(lo) * per_week,
                "diff_week_hi": float(hi) * per_week,
                "safety_ok": bool(safety_ok),
                "savings_ok": bool(savings_ok),
                "passes": bool(safety_ok and savings_ok),
                "verdict": verdict,
            }
        )
    sites = pd.DataFrame(rows)

    n_dec, k = int(sites["decided"].sum()), int(sites["early_cand"].sum())
    ub = upper_bound(k, n_dec)
    fleet_ok = ub <= C.EARLY_LIMIT
    new_all = sorted({p for lst in sites["new_products"] for p in lst})
    if sites["passes"].all() and fleet_ok:
        release = "Eligible for the canary" if not new_all else f"Partial: {', '.join(new_all)} stays on the timer"
    else:
        release = "Blocked"
    fleet = {
        "decided": n_dec,
        "early": k,
        "early_raw": int(sites["early_raw"].sum()),
        "upper": ub,
        "ok": bool(fleet_ok),
        "release": release,
        "site_upper_zero": upper_bound(0, int(sites["decided"].min())),
        "steps_to_prove": steps_to_prove(),
    }
    return {"sites": sites, "products": products, "fleet": fleet}
