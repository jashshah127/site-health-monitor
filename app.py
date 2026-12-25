"""Site Health Monitor: entry point.

Builds the run context, the sidebar, a status strip shown on every page, and the top navigation.
Each page lives in ui/pages; all domain logic lives in shm/. Built by Jash Shah for Laminar's Data Scientist,
Technical Customer Success interview. All plant data is simulated.

Run locally:  streamlit run app.py
"""

from __future__ import annotations

import os

import streamlit as st

from shm import config as C
from shm.brief import build_brief
from shm.simulate import day_to_date
from ui import state, tour
from ui.components import esc, fdate, site_label, status_strip, usd
from ui.pages import exec_summary, fleet, gate, handover, intake, method, migration, note, plant, site
from ui.theme import CSS

st.set_page_config(page_title="Site Health Monitor", page_icon="💧", layout="wide")
st.markdown(CSS, unsafe_allow_html=True)
state.init_state()
scenario = st.session_state["scenario"]

with st.sidebar:
    tour.controls()
    st.markdown("#### Site")
    site_key = st.selectbox("Site", list(C.SITES), format_func=site_label, label_visibility="collapsed", key="site_select")
    with st.expander("Cost assumptions"):
        line = st.number_input("Line time, $ per minute", 0.0, 500.0, C.COSTS["line_usd_per_min"], 1.0)
        water = st.number_input("Water and effluent, $ per m³", 0.0, 50.0, C.COSTS["water_usd_per_m3"], 0.25)
        caustic = st.number_input("Caustic and heat, $ per minute", 0.0, 50.0, C.COSTS["caustic_usd_per_min"], 0.1)
        st.caption("Everything recomputes. Set line time to 0 to count cash savings only.")
        if line == water == caustic == 0:  # nothing is worth anything, so there is no business case to measure against
            st.warning("With every cost at zero there's no business case to measure against, so the defaults stay in use.")
            line, water, caustic = C.COSTS["line_usd_per_min"], C.COSTS["water_usd_per_m3"], C.COSTS["caustic_usd_per_min"]
    st.markdown("#### Test a fault")
    with st.form("fault_form", border=False):
        st.selectbox("Site", list(C.SITES), format_func=site_label, key="f_site")
        st.selectbox("Fault", list(C.FAULTS), format_func=lambda k: C.FAULTS[k], key="f_kind")
        st.select_slider(
            "Starts on",
            options=list(range(C.FAULT_DAYS[0], C.FAULT_DAYS[1] + 1)),
            value=147,
            format_func=lambda d: fdate(day_to_date(d)),
            key="f_start",
        )
        st.form_submit_button("Inject the fault", on_click=state.apply_fault, type="primary", width="stretch")
    if scenario:
        st.button("Reset to the original sites", on_click=state.clear_fault, width="stretch")
    st.caption("Faults start after both models were built. The monitor isn't told what you picked; it has to find it.")
    pdf_slot = st.empty()
    st.divider()
    st.caption(
        "All plant data here is simulated from washout physics. No Laminar data, customers or internals are used. Built by Jash Shah."
    )

costs = (line, water, caustic)
analysis = state.analysis_for(costs, scenario)
brief = build_brief(analysis)
api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
exec_key = f"exec_{costs}_{scenario}"
exec_text, exec_source, _ = state.resolve_draft(st.session_state.get(exec_key) or {}, brief["summary"], brief["facts"], api_key, "summary")
ctx = state.Ctx(
    state.fleet_for(scenario),
    analysis,
    brief,
    site_key,
    scenario,
    costs,
    api_key,
    exec_key,
    exec_text,
    exec_source,
    state.exec_pdf(costs, scenario, exec_text),
)
pdf_slot.download_button(
    "Exec summary PDF",
    data=ctx.pdf,
    file_name=ctx.pdf_name,
    mime="application/pdf",
    icon=":material/download:",
    on_click="ignore",
    key="pdf_sidebar",
    width="stretch",
)

# A status strip on every page: the four things anyone should know first. A tone marks a reading as abnormal.
tri, day = ctx.tri, ctx.day
last28 = day[day["day"] > C.AS_OF_DAY - 28]
early = int(last28["early"].sum())
share = float(last28["usd"].sum()) / (4 * sum(analysis["case"].values()))
stake = sum(t["stake_week"] for t in tri.values())
issues = [s for s, t in tri.items() if t["cause"] != "healthy"]
risk = min(issues, key=lambda s: tri[s]["renewal_days"]) if issues else None
st.markdown(
    status_strip(
        [
            (
                "Cleaning safety",
                "No early calls" if early == 0 else f"{early} early calls",
                "last 4 weeks, all sites",
                "safety" if early else None,
            ),
            ("Business case delivered", f"{share:.0%}", "last 4 weeks, simulated", "plant" if share < 0.9 else None),
            ("Savings at stake", f"{usd(stake)} a week", f"{len(issues)} of {len(tri)} sites need action", "plant" if stake > 0 else None),
            (
                "Next renewal at risk",
                f"{C.SITES[risk]['name']}, {tri[risk]['renewal_days']} days" if risk else "None",
                f"renews {fdate(C.SITES[risk]['renewal'])}" if risk else "all sites on track",
                "sensor" if risk and tri[risk]["renewal_days"] < 60 else None,
            ),
        ]
    ),
    unsafe_allow_html=True,
)

if scenario:
    s0, f0, d0 = scenario
    t0 = tri[s0]
    if t0["cause"] != "healthy":
        lag = t0["first"][t0["cause"]] - d0
        when = "the same day it started" if lag <= 0 else f"{lag} day{'s' if lag != 1 else ''} after it started"
        caught = f" Caught on {fdate(day_to_date(t0['first'][t0['cause']]))}, {when}. Diagnosis: {t0['cause_label']}."
    else:
        caught = " Not caught yet."
    own = (
        f" {C.SITES[s0]['name']}'s own scripted issue is switched off so this fault shows on its own."
        if any(k in C.SITES[s0] for k in ("sensor_drift", "flow_drop", "fixed_recipe"))
        else ""
    )
    st.markdown(
        f"<div class='sandbox'><b>Fault test at {esc(site_label(s0))}:</b> {esc(C.FAULTS[f0])}, starting "
        f"{fdate(day_to_date(d0))}.{esc(caught)}{esc(own)} Every page now reflects it.</div>",
        unsafe_allow_html=True,
    )


if tour_html := tour.banner():
    st.markdown(tour_html, unsafe_allow_html=True)


def _page(module):
    def run() -> None:
        module.render(ctx)

    run.__name__ = module.__name__.rsplit(".", 1)[-1]
    return run


PAGES = {
    "plant": st.Page(_page(plant), title="Plant view", url_path="plant-view"),
    "exec": st.Page(_page(exec_summary), title="Exec summary", url_path="exec-summary", default=True),
    "fleet": st.Page(_page(fleet), title="Fleet", url_path="fleet"),
    "site": st.Page(_page(site), title="Site", url_path="site"),
    "handover": st.Page(_page(handover), title="Handover", url_path="handover"),
    "intake": st.Page(_page(intake), title="Data intake", url_path="data-intake"),
    "gate": st.Page(_page(gate), title="Upgrade gate", url_path="upgrade-gate"),
    "migration": st.Page(_page(migration), title="Migration", url_path="migration"),
    "note": st.Page(_page(note), title="Customer note", url_path="customer-note"),
    "method": st.Page(_page(method), title="How it works", url_path="how-it-works"),
}
nav = st.navigation(list(PAGES.values()), position="top")
if (goto := st.session_state.pop("goto", None)) in PAGES:
    st.switch_page(PAGES[goto])
nav.run()
