"""The data layer: endpoint decisions, daily metrics behind the five checks, business cases and the ledger.

Five checks run every day on rolling windows (triage.py reads them), each pointing at a different owner:
  safety   verified early calls                          -> stop and make it safe
  sensor   fresh water should read 0 (known-state check)  -> the instrument
  inputs   product signatures outside the normal range    -> the model has to learn the product
  heating  caustic temperature below its controller band  -> the customer's heater
  plant    washout slower while CIP flow is lower         -> the customer's pump
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C


def money(df: pd.DataFrame, col: str, costs: dict) -> pd.Series:
    """Dollar savings of each step against the timer recipe, at the given cost assumptions.
    An early call saves nothing: savings only count on cleans that were actually clean."""
    mins = (df["fixed_min"] - df[col]).clip(lower=0.0).where(df[col] >= df["t_true"], 0.0)
    rinse = df["phase"].isin(C.RINSE_PHASES)
    water = (mins * df["flow_m3h"] / 60.0 * costs["water_usd_per_m3"]).where(rinse, 0.0)
    caustic = (mins * costs["caustic_usd_per_min"]).where(~rinse, 0.0)
    return mins * costs["line_usd_per_min"] + water + caustic


def add_decisions(steps: pd.DataFrame, models: dict) -> pd.DataFrame:
    d = steps.copy()
    d["baseline_min"] = np.where(d["mode"].eq("fixed"), d["fixed_min"], d["v1_min"])  # what production did
    for name, m in models.items():
        d[f"{name}_min"] = m.decide(d)  # production configuration: guard on
        d[f"{name}_raw_min"] = m.decide(d, guard=False)  # the model alone, to show what the guard catches
        d[f"{name}_abstain"] = ~m.familiar(d["signature"].to_numpy())
    return d


def references(cycles: pd.DataFrame, dec: pd.DataFrame) -> dict:
    rc = cycles[cycles["week"].between(*C.REFERENCE_WEEKS)]
    rp = dec[dec["week"].between(*C.REFERENCE_WEEKS)]
    refs = {}
    for s in C.SITES:
        c, p = rc[rc["site"] == s], rp[rp["site"] == s]
        refs[s] = {
            "sig_lo": float(c["signature"].min() - C.SIGNATURE_PAD),
            "sig_hi": float(c["signature"].max() + C.SIGNATURE_PAD),
            "flow": float(c["flow_m3h"].mean()),
            "noise": float(c["ks_sd"].median()),
            "tau": p.groupby("phase")["tau_fit"].median().to_dict(),
            "temp": float(c["caustic_temp"].mean()),
        }
    return refs


def daily(cycles: pd.DataFrame, dec: pd.DataFrame, costs: dict, refs: dict) -> pd.DataFrame:
    d = dec[["site", "day", "phase", "fixed_min", "flow_m3h", "baseline_min", "t_true", "tau_fit"]].copy()
    d["usd"] = money(d, "baseline_min", costs)
    d["early"] = (d["baseline_min"] < d["t_true"]).astype(int)
    ref_tau = {(s, ph): v for s, r in refs.items() for ph, v in r["tau"].items()}
    d["tau_ratio"] = d["tau_fit"] / [ref_tau[k] for k in zip(d["site"], d["phase"], strict=False)]

    c = cycles[["site", "day", "signature", "known_state", "ks_sd", "flow_m3h", "caustic_temp"]].copy()
    c["temp_ratio"] = c["caustic_temp"] / C.TEMP_SET["caustic_wash"]
    lo = c["site"].map({s: r["sig_lo"] for s, r in refs.items()})
    hi = c["site"].map({s: r["sig_hi"] for s, r in refs.items()})
    c["novel"] = ((c["signature"] < lo) | (c["signature"] > hi)).astype(float)
    c["flow_ratio"] = c["flow_m3h"] / c["site"].map({s: r["flow"] for s, r in refs.items()})
    c["noise_ratio"] = c["ks_sd"] / c["site"].map({s: r["noise"] for s, r in refs.items()})

    per_step = d.groupby(["site", "day"]).agg(
        usd=("usd", "sum"), early=("early", "sum"), n=("early", "size"), tau_ratio=("tau_ratio", "median")
    )
    per_cycle = c.groupby(["site", "day"]).agg(
        ks=("known_state", "mean"),
        novel=("novel", "mean"),
        flow_ratio=("flow_ratio", "mean"),
        noise_ratio=("noise_ratio", "median"),
        temp_ratio=("temp_ratio", "mean"),
        temp=("caustic_temp", "mean"),
    )
    out = per_step.join(per_cycle).reset_index().sort_values(["site", "day"]).reset_index(drop=True)
    g = out.groupby("site")
    roll = lambda col, n, how: g[col].transform(lambda x: getattr(x.rolling(n, min_periods=1), how)())
    out["ks_3d"] = roll("ks", 3, "mean")
    out["early_7d"] = roll("early", 7, "sum") / roll("n", 7, "sum")
    out["novel_7d"] = roll("novel", 7, "mean")
    out["tau_14d"] = roll("tau_ratio", 14, "median")
    out["flow_14d"] = roll("flow_ratio", 14, "mean")
    out["temp_14d"] = roll("temp", 14, "mean")
    out["week"] = out["day"] // 7 + 1
    out["date"] = pd.Timestamp(C.START_DATE) + pd.to_timedelta(out["day"], unit="D")
    return out


def business_case(day: pd.DataFrame) -> dict:
    ref = day[day["week"].between(*C.REFERENCE_WEEKS)]
    weekly_mean = ref.groupby(["site", "week"])["usd"].sum().groupby("site").mean()
    return {s: float(round(v * C.BUSINESS_CASE_FACTOR, -1)) for s, v in weekly_mean.items()}


def weekly(day: pd.DataFrame, case: dict) -> pd.DataFrame:
    w = (
        day.groupby(["site", "week"])
        .agg(
            usd=("usd", "sum"),
            early=("early", "sum"),
            n=("n", "sum"),
            ks=("ks", "mean"),
            novel=("novel", "mean"),
            tau=("tau_ratio", "median"),
            flow=("flow_ratio", "mean"),
            noise=("noise_ratio", "median"),
            temp=("temp_ratio", "mean"),
        )
        .reset_index()
    )
    w["early_rate"] = w["early"] / w["n"]
    w["case_usd"] = w["site"].map(case)
    w["delivered"] = w["usd"] / w["case_usd"]
    w["week_start"] = pd.Timestamp(C.START_DATE) + pd.to_timedelta((w["week"] - 1) * 7, unit="D")
    return w


# ---------------------------------------------------------------- ledger


def ledger(dec: pd.DataFrame, costs: dict, first_day: int, last_day: int) -> pd.DataFrame:
    """Where every dollar comes from: minutes saved against each cycle's own timer recipe, split into
    direct savings (water, chemicals, heat) and capacity (line time at the plant's rate)."""
    d = dec[dec["day"].between(first_day, last_day)].copy()
    d["mins"] = (d["fixed_min"] - d["baseline_min"]).clip(lower=0.0).where(d["baseline_min"] >= d["t_true"], 0.0)
    rinse = d["phase"].isin(C.RINSE_PHASES)
    d["water_m3"] = (d["mins"] * d["flow_m3h"] / 60.0).where(rinse, 0.0)
    d["caustic_min"] = d["mins"].where(~rinse, 0.0)
    rows = []
    for s in C.SITES:
        g = d[d["site"] == s]
        cleans = g["cycle_id"].nunique()
        water_usd = float(g["water_m3"].sum()) * costs["water_usd_per_m3"]
        chem_usd = float(g["caustic_min"].sum()) * costs["caustic_usd_per_min"]
        capacity = float(g["mins"].sum()) * costs["line_usd_per_min"]
        rows.append(
            {
                "site": s,
                "cleans": cleans,
                "timer_min": float(g["fixed_min"].sum()) / cleans,
                "actual_min": float(g["baseline_min"].sum()) / cleans,
                "saved_min": float(g["mins"].sum()) / cleans,
                "line_hours": float(g["mins"].sum()) / 60.0,
                "water_m3": float(g["water_m3"].sum()),
                "water_usd": water_usd,
                "chem_usd": chem_usd,
                "direct_usd": water_usd + chem_usd,
                "capacity_usd": capacity,
                "total_usd": water_usd + chem_usd + capacity,
            }
        )
    return pd.DataFrame(rows)


def round_to_total(values) -> list[int]:
    """Whole dollars that add up exactly to the rounded total (largest remainder), so tables and bridges never drift by $1."""
    vals = [float(v) for v in values]
    out = [int(v // 1) for v in vals]
    extra = round(sum(vals)) - sum(out)
    for i in sorted(range(len(vals)), key=lambda i: vals[i] - out[i], reverse=True)[: max(0, extra)]:
        out[i] += 1
    return out
