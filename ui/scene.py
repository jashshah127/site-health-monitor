"""Plant view: one interactive scene that zooms from the fleet to a site, into its sensor, down to one cleaning cycle.

This module only gathers data. Every number comes from the same analysis the other pages use, so the scene can never
disagree with them. The drawing lives in scene.html and runs in the browser.
"""

from __future__ import annotations

import base64
import functools
import json
from pathlib import Path
from typing import Any

import pandas as pd

from shm import config as C
from shm.handover import handover
from shm.simulate import day_to_date, generate_cycle

from .components import fdate, fdate_y
from .theme import TEXT, TINT, TONE, tone

HERE = Path(__file__).parent
FONTS = HERE.parent / "static" / "fonts"
TANKS = {"Dairy": "Milk silos", "Brewery": "Bright beer tanks", "Juice and nectar": "Juice tanks", "Soft drinks": "Syrup tanks"}
PHASE = {"pre_rinse": "Pre-rinse", "caustic_wash": "Caustic wash", "final_rinse": "Final rinse"}
SIGNALS = {"zero": "Residue index", "signature": "Spectral signature", "flow": "CIP supply flow", "temp": "Caustic temperature"}
SERIES_DAYS = 56  # eight weeks of daily readings behind each signal card


def _r(values: Any, nd: int = 3) -> list[float]:
    return [round(float(v), nd) for v in values]


def pick_cycle(fleet: Any, s: str) -> pd.Series:
    """The cycle the Site page opens on: the newest, or the newest run of the product that matters at this site."""
    cfg = fleet.sites[s]
    recent = fleet.cycles[(fleet.cycles["site"] == s) & (fleet.cycles["day"] > C.AS_OF_DAY - 7)].sort_values(
        ["day", "slot"], ascending=False
    )
    focus = [r["product"] for r in [cfg.get("fixed_recipe") or {}] if r] + [p["name"] for p in cfg["products"] if "from_day" in p]
    for _, row in recent.iterrows():
        if row["product"] in focus:
            return row
    return recent.iloc[0]


def cycle_data(fleet: Any, s: str) -> dict:
    row = pick_cycle(fleet, s)
    _, steps = generate_cycle(s, int(row["day"]), int(row["slot"]), int(row["seed"]), fleet.sites)
    dd = fleet.dec[fleet.dec["cycle_id"] == row["cycle_id"]].set_index("phase")
    phases = []
    for p in steps:
        r = dd.loc[p["phase"]]
        k = slice(None, None, 2)  # every 10 seconds is plenty for the drawing
        phases.append(
            {
                "phase": p["phase"],
                "label": PHASE.get(p["phase"], p["phase"]),
                "setpoint": C.TEMP_SET[p["phase"]],
                "timer": float(p["fixed_min"]),
                "clean": round(float(r["t_true"]), 2),
                "today": round(float(r["baseline_min"]), 2),
                "v21": round(float(r["v2.1_min"]), 2),
                "v21Abstain": bool(r["v2.1_abstain"]),
                "t": _r(p["t"][k], 3),
                "y": _r(p["y"][k], 3),
                "c": _r(p["c"][k], 3),
                "flow": _r(p["flow"][k], 2),
                "temp": _r(p["temp"][k], 2),
                "cond": _r(p["cond"][k], 2),
            }
        )
    return {
        "label": f"{fdate(row['date'])}, clean {int(row['slot']) + 1} of 2: {row['product']}",
        "date": fdate(row["date"]),
        "product": str(row["product"]),
        "today": "timer recipe" if row["mode"] == "fixed" else "v1 rule",
        "flow": round(float(row["flow_m3h"]), 1),
        "caustic": round(float(row["caustic_temp"]), 1),
        "threshold": C.CLEAN_THRESHOLD,
        "phases": phases,
    }


def site_data(analysis: dict, fleet: Any, s: str) -> dict:
    t, cfg = analysis["triage"][s], fleet.sites[s]
    key = tone(t)
    d = analysis["day"]
    d = d[(d["site"] == s) & (d["day"] > C.AS_OF_DAY - SERIES_DAYS)].sort_values("day")
    h = handover(analysis, fleet, s)
    sig = {x["signal"]: x for x in h["signals"]}
    first = {c: (fdate(day_to_date(v)) if v is not None else None) for c, v in t["first"].items()}
    new = [p["name"] for p in cfg["products"] if "from_day" in p]
    profile = dict(h["profile"])
    return {
        "name": cfg["name"],
        "industry": cfg["industry"],
        "region": cfg["region"],
        "tanks": TANKS.get(cfg["industry"], "Product tanks"),
        "products": [p["name"] for p in cfg["products"]],
        "newProduct": new[0] if new else None,
        "circuit": cfg["circuit"],
        "circuits": int(cfg["circuits"]),
        "status": t["status"],
        "tone": key,
        "cause": t["cause"],
        "causeLabel": t["cause_label"],
        "headline": t["headline"],
        "findings": [e["text"] for e in t["evidence"] if e["kind"] == "finding"],
        "ruledOut": [e["text"] for e in t["evidence"] if e["kind"] != "finding"],
        "action": t["action"],
        "nextAction": t["next_action"],
        "stakeWeek": round(float(t["stake_week"])),
        "delivered28": round(float(t["delivered_28"]), 3),
        "renewal": fdate_y(C.SITES[s]["renewal"]),
        "renewalDays": int(t["renewal_days"]),
        "first": first,
        "recipe": profile.get("Cleaning recipe", ""),
        "sensor": profile.get("Sensor", ""),
        "model": profile.get("Model in production", ""),
        "signals": {
            k: {"tag": sig[name]["tag"], "status": sig[name]["status"], "abnormal": bool(sig[name]["abnormal"])}
            for k, name in SIGNALS.items()
            if name in sig
        },
        "series": {
            "dates": [fdate(x) for x in d["date"]],
            "days": [int(x) for x in d["day"]],
            "zero": _r(d["ks_3d"]),
            "novel": _r(d["novel_7d"]),
            "flow": _r(d["flow_14d"], 4),  # four places, so "down 12%" rounds the way the Site page does
            "temp": _r(d["temp_14d"], 2),
            "noise": _r(d["noise_ratio"]),
        },
        "cycle": cycle_data(fleet, s),
    }


def build_scene(analysis: dict, fleet: Any, focus: str) -> dict:
    tri, day = analysis["triage"], analysis["day"]
    last28 = day[day["day"] > C.AS_OF_DAY - 28]
    issues = [s for s, t in tri.items() if t["cause"] != "healthy"]
    risk = min(issues, key=lambda s: tri[s]["renewal_days"]) if issues else None
    return {
        "asOf": fdate_y(day_to_date(C.AS_OF_DAY)),
        "focus": focus,
        "strip": {
            "early": int(last28["early"].sum()),
            "share": round(float(last28["usd"].sum()) / (4 * sum(analysis["case"].values())), 3),
            "stake": round(sum(float(t["stake_week"]) for t in tri.values())),
            "issues": len(issues),
            "risk": risk,
            "riskDays": int(tri[risk]["renewal_days"]) if risk else None,
        },
        "limits": {
            "zero": C.KNOWN_STATE_LIMIT,
            "novel": C.NOVEL_LIMIT,
            "flow": C.FLOW_LIMIT,
            "temp": C.TEMP_LIMIT,
            "tempSet": C.TEMP_SET["caustic_wash"],
        },
        "tones": {"tone": TONE, "tint": TINT, "text": TEXT},
        "sites": {s: site_data(analysis, fleet, s) for s in C.SITES},
    }


@functools.lru_cache(maxsize=1)
def _template() -> str:
    """The scene with the app's own IBM Plex faces inlined, so it renders the same locally and on Render."""
    html = (HERE / "scene.html").read_text(encoding="utf-8")
    for slot, name in (("__FONT_TEXT__", "IBMPlexSans-Regular.ttf"), ("__FONT_NARROW__", "IBMPlexSansCondensed-SemiBold.ttf")):
        html = html.replace(slot, base64.b64encode((FONTS / name).read_bytes()).decode("ascii"))
    return html


def scene_html(payload: dict) -> str:
    data = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return _template().replace("__PAYLOAD__", data)
