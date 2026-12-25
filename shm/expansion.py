"""Expansion finder: CIP circuits still on timers, valued at the savings already proven on the circuit Laminar covers."""

from __future__ import annotations

from typing import Any

from . import config as C
from .monitor import ledger

WHEN = {
    "healthy": "Ready now",
    "sensor": "After the fix is verified",
    "inputs": "After the v2.1 trial",
    "plant": "After the pump is fixed",
    "heating": "After the heater is fixed",
    "safety": "After it's safe and retrained",
}


def expansion(analysis: dict, fleet: Any) -> list[dict]:
    """Per site: circuits on timers, what they'd save at a conservative share of the proven business case, how much of it is cash,
    and when to raise it. Expansion waits until the current deployment is delivering: fix first, then grow."""
    case, tri = analysis["case"], analysis["triage"]
    ref = ledger(fleet.dec, analysis["costs"], 0, C.REFERENCE_WEEKS[1] * 7 - 1).set_index("site")
    rows = []
    for s, cfg in fleet.sites.items():
        cause = tri[s]["cause"]
        open_circuits = int(cfg["circuits"]) - 1
        per_week = case[s] * C.CIRCUIT_FACTOR
        year = open_circuits * per_week * C.WEEKS_PER_YEAR
        cash_share = float(ref.loc[s, "direct_usd"] / ref.loc[s, "total_usd"])
        rows.append(
            {
                "site": s,
                "circuits": int(cfg["circuits"]),
                "open": open_circuits,
                "per_circuit_week": per_week,
                "potential_year": year,
                "cash_year": year * cash_share,
                "ready": cause == "healthy",
                "when": WHEN[cause],
            }
        )
    return rows
