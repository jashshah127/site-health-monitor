"""Cached data access, session state and the per-run context. Nothing here draws to the page."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import date

import pandas as pd
import streamlit as st

from shm import config as C
from shm.brief import ai_summary, build_brief
from shm.models import EndpointModel, early_fit, legacy_decision
from shm.notes import ai_note, check_note, template_note
from shm.pdf import build_pdf
from shm.pipeline import Fleet, analyze, build_fleet, inject
from shm.renewal_pack import build_renewal_pack
from shm.simulate import day_to_date, generate_cycle

from .components import reasons

Costs = tuple[float, float, float]
Scenario = tuple[str, str, int] | None


@st.cache_resource(show_spinner="Simulating four plants and training the models...")
def base_fleet() -> Fleet:
    return build_fleet()


@st.cache_resource(show_spinner="Re-simulating the site with the fault...")
def fleet_for(scenario: Scenario) -> Fleet:
    return base_fleet() if scenario is None else inject(base_fleet(), *scenario)


def cost_dict(costs: Costs) -> dict[str, float]:
    return {"line_usd_per_min": costs[0], "water_usd_per_m3": costs[1], "caustic_usd_per_min": costs[2]}


@st.cache_data(show_spinner=False)
def analysis_for(costs: Costs, scenario: Scenario) -> dict:
    return analyze(fleet_for(scenario), cost_dict(costs))


@st.cache_data(show_spinner=False)
def exec_pdf(costs: Costs, scenario: Scenario, summary: str) -> bytes:
    a = analysis_for(costs, scenario)
    return build_pdf(build_brief(a), a["week"], summary)


@st.cache_data(show_spinner="Writing the renewal pack...")
def renewal_pack_pdf(costs: Costs, scenario: Scenario, site: str) -> bytes:
    return build_renewal_pack(analysis_for(costs, scenario), fleet_for(scenario), site)


@st.cache_resource(show_spinner=False)
def edge_timing() -> tuple[float, float]:
    """Milliseconds per decision on this server, for v1 and v2.1. Gateway hardware will differ."""
    cyc, steps = generate_cycle("A", 10, 0, 12345)
    p, m = steps[1], base_fleet().models["v2.1"]
    t0 = time.perf_counter()
    for _ in range(400):
        legacy_decision(p["t"], p["y"], p["fixed_min"])
    v1 = (time.perf_counter() - t0) / 400 * 1000
    t0 = time.perf_counter()
    for _ in range(200):
        log_y0, tau_fit = early_fit(p["t"], p["y"], cyc["known_state"])
        m.decide(pd.DataFrame({"signature": [cyc["signature"]], "fixed_min": [p["fixed_min"]], "log_y0": [log_y0], "tau_fit": [tau_fit]}))
    return v1, (time.perf_counter() - t0) / 200 * 1000


def config_hash(m: EndpointModel) -> str:
    blob = json.dumps(
        {
            "model": m.name,
            "fit": m.fit_weeks,
            "calib": m.calib_weeks,
            "margin": round(m.margin, 6),
            "guard": C.GUARD_DISTANCE,
            "fit_window_s": C.FIT_WINDOW_S,
            "threshold": C.CLEAN_THRESHOLD,
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()[:8]


# ---------------------------------------------------------------- session state and callbacks


def init_state() -> None:
    st.session_state.setdefault("site_select", "B")
    st.session_state.setdefault("scenario", None)
    st.session_state.setdefault("cand", "v2.1")
    st.session_state.setdefault("tour", None)


def apply_fault() -> None:
    st.session_state["scenario"] = (st.session_state["f_site"], st.session_state["f_kind"], int(st.session_state["f_start"]))
    st.session_state["site_select"] = st.session_state["f_site"]


def clear_fault() -> None:
    st.session_state["scenario"] = None


def open_page(page: str) -> None:
    st.session_state["goto"] = page


def open_site(site: str) -> None:
    st.session_state["site_select"] = site
    st.session_state["goto"] = "site"


def rewrite_exec(state_key: str, brief: dict, api_key: str) -> None:
    try:
        text = ai_summary(brief, api_key)
        st.session_state[state_key] = {"text": text, **check_note(text, brief["facts"], brief["summary"])}
    except Exception as exc:  # network, auth or quota problems fall back to the template
        st.session_state[state_key] = {"error": type(exc).__name__}


def rewrite_note(state_key: str, cause: str, facts: dict, api_key: str) -> None:
    try:
        text = ai_note(cause, facts, api_key)
        st.session_state[state_key] = {"text": text, **check_note(text, facts, template_note(cause, facts))}
    except Exception as exc:
        st.session_state[state_key] = {"error": type(exc).__name__}


def resolve_draft(state: dict, template: str, facts: dict, api_key: str, what: str) -> tuple[str, str, dict]:
    """Which text to show (an accepted AI draft or the template), the caption explaining why, and its check results."""
    if state.get("ok"):
        return (
            state["text"],
            (
                "Rewritten by AI from the template. Every number matches the computed facts, nothing was dropped and "
                "there are no absolute claims."
            ),
            state,
        )
    res = check_note(template, facts, template)
    if state.get("text"):
        return template, f"AI draft rejected: it {reasons(state)}. Showing the template {what}.", res
    if state.get("error"):
        return template, f"The AI call failed ({state['error']}). Showing the template {what}.", res
    hint = "" if api_key else " Set ANTHROPIC_API_KEY to let Claude rewrite it; the same checks apply."
    return template, f"Template {what}. All {res['n']} numbers match the computed facts.{hint}", res


@dataclass
class Ctx:
    """Everything a page needs for one run of the script."""

    fleet: Fleet
    analysis: dict
    brief: dict
    site: str
    scenario: Scenario
    costs: Costs
    api_key: str
    exec_key: str
    exec_text: str
    exec_source: str
    pdf: bytes

    @property
    def tri(self) -> dict:
        return self.analysis["triage"]

    @property
    def day(self) -> pd.DataFrame:
        return self.analysis["day"]

    @property
    def week(self) -> pd.DataFrame:
        return self.analysis["week"]

    @property
    def gates(self) -> dict:
        return self.analysis["gates"]

    @property
    def as_of(self) -> date:
        return day_to_date(C.AS_OF_DAY)

    @property
    def pdf_name(self) -> str:
        return f"site-health-exec-summary-{self.as_of:%Y-%m-%d}.pdf"
