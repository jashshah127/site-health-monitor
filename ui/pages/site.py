"""Site: the diagnosis and who acts, one cleaning cycle in detail, the renewal plan and the checks behind it."""

from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from shm import config as C
from shm.bridge import site_bridge
from shm.handover import plant_questions
from shm.renewal import renewal_plan
from shm.simulate import generate_cycle

from ..charts import bridge_chart, checks_grid, cycle_chart, site_savings
from ..components import esc, fdate, fdate_y, heading, incident_card, md, readouts, section, site_label, stat, table, usd
from ..state import Ctx, open_page, renewal_pack_pdf
from ..theme import TONE, tone

PLOT = {"displayModeBar": False}


def _call(v: float, truth: float) -> str:
    return f"{v:.1f} min" + (" <b style='color:#A3361F'>early</b>" if v < truth else "")


def render(ctx: Ctx) -> None:
    s, t = ctx.site, ctx.tri[ctx.site]
    cfg = ctx.fleet.sites[s]
    st.markdown(heading(f"{site_label(s)}", f"{cfg['region']}. Renews {fdate_y(C.SITES[s]['renewal'])}."), unsafe_allow_html=True)
    st.markdown(incident_card(t), unsafe_allow_html=True)
    asks = "".join(f"<li>{esc(q)}</li>" for q in plant_questions(ctx.analysis, ctx.fleet, s))
    st.markdown(f"<div class='ask'><div class='subhead'>Confirm with the plant engineer</div><ol>{asks}</ol></div>", unsafe_allow_html=True)
    st.button("Open the site handover", on_click=open_page, args=("handover",), key=f"handover_{s}")
    st.markdown(
        readouts(
            [
                ("Simulated savings, last 7 days", usd(t["last7"]), f"{t['delivered_7']:.0%} of business case"),
                ("Business case per week", usd(t["case_week"]), "set at go-live"),
                ("Early calls, last 4 weeks", f"{t['early_28_k']} of {t['early_28_n']}", "verified cleaning steps"),
                ("Renewal", fdate_y(C.SITES[s]["renewal"]), f"in {t['renewal_days']} days"),
            ]
        ),
        unsafe_allow_html=True,
    )

    st.markdown(section("Inside one cleaning cycle"), unsafe_allow_html=True)
    recent = ctx.fleet.cycles[(ctx.fleet.cycles["site"] == s) & (ctx.fleet.cycles["day"] > C.AS_OF_DAY - 7)].sort_values(
        ["day", "slot"], ascending=False
    )
    ids = recent["cycle_id"].tolist()
    label = {r.cycle_id: f"{fdate(r.date)}, clean {r.slot + 1} of 2: {r.product}" for r in recent.itertuples()}
    focus = [r["product"] for r in [cfg.get("fixed_recipe") or {}] if r] + [p["name"] for p in cfg["products"] if "from_day" in p]
    default = next((i for i, cid in enumerate(ids) if any(label[cid].endswith(f) for f in focus)), 0)
    cid = st.selectbox("Cycle", ids, index=default, format_func=lambda c: label[c], key=f"cycle_{s}_{ctx.scenario}")
    row = recent.set_index("cycle_id").loc[cid]
    _, steps = generate_cycle(s, int(row["day"]), int(row["slot"]), int(row["seed"]), ctx.fleet.sites)
    dd = ctx.fleet.dec[ctx.fleet.dec["cycle_id"] == cid].set_index("phase")
    today = "Today's call (timer recipe)" if row["mode"] == "fixed" else "Today's call (v1 rule)"
    st.plotly_chart(cycle_chart(steps, dd, today, t), width="stretch", config=PLOT)

    m21, ref = ctx.fleet.models["v2.1"], ctx.fleet.refs[s]
    rows = []
    for p in steps:
        r = dd.loc[p["phase"]]
        exp_tau = ref["tau"][p["phase"]] * ref["flow"] / float(row["flow_m3h"])
        fit_ok = bool(np.isfinite(r["tau_fit"]) and np.isfinite(r["log_y0"]))
        if bool(r["v2.1_abstain"]):
            pred = "Abstains: new product, timer runs"
        elif fit_ok:
            pt = float(m21.predict_clean_min(pd.DataFrame([r[["signature", "log_y0", "tau_fit"]]]))[0])
            pred = f"{pt:.1f} min <span class='muted'>(90%: {pt * np.exp(m21.band[0]):.1f} to {pt * np.exp(m21.band[1]):.1f})</span>"
        else:
            pred = "No reliable fit: timer runs"
        rows.append(
            [
                esc(C.PHASE_LABEL[p["phase"]]),
                f"{r['tau_fit']:.2f} vs {exp_tau:.2f} <span class='muted'>({r['tau_fit'] / exp_tau - 1:+.0%})</span>" if fit_ok else "n/a",
                pred,
                _call(r["v2.1_min"], r["t_true"]),
                _call(r["baseline_min"], r["t_true"]),
                f"{r['t_true']:.1f} min",
                f"{r['fixed_min']:.0f} min",
            ]
        )
    st.markdown(
        table(
            [
                "Step",
                "Washout time constant, fitted vs expected at this flow (min)",
                "v2.1 predicts clean at",
                "v2.1 call, with margin",
                "Today",
                "Actually clean",
                "Timer",
            ],
            rows,
            [11, 22, 22, 12, 12, 11, 10],
        ),
        unsafe_allow_html=True,
    )
    st.caption(
        "v2.1 reads only the first two minutes of a step. It removes the sensor zero, fits the washout curve, predicts when residue "
        "drops under the clean line and adds its safety margin. If the fitted time constant matches the one expected at today's flow, "
        "slower rinses come from lower flow, not dirtier lines."
    )

    plan = renewal_plan(s, t, ctx.day)
    if plan:
        st.markdown(section(f"Renewal plan: {plan['days']} days to {fdate_y(plan['renewal'])}"), unsafe_allow_html=True)
        if t["cause"] == "safety":
            st.markdown(
                "This is a safety issue before it's a savings issue: the plan makes cleaning safe today, then rebuilds the savings "
                "with a model that has seen the product."
            )
        else:
            st.markdown(
                md(
                    f"Against the business case, this issue has cost about **{usd(plan['cost'])}** since {fdate(plan['since'])}. "
                    "Each phase has an owner and a finish line, so the customer sees the recovery before the renewal review."
                )
            )
        st.markdown(
            table(
                ["Phase", "Dates", "What happens", "Owner", "Done when"],
                [
                    [
                        f"<b>{esc(p['phase'])}</b>",
                        esc(f"{fdate(p['start'])} to {fdate(p['end'])}"),
                        esc(p["what"]),
                        esc(p["owner"]),
                        esc(p["done"]),
                    ]
                    for p in plan["phases"]
                ],
                [11, 13, 40, 18, 18],
            ),
            unsafe_allow_html=True,
        )

    st.markdown(section("Renewal pack"), unsafe_allow_html=True)
    st.markdown(
        f"The document to bring to the {fdate_y(C.SITES[s]['renewal'])} renewal review: savings since go-live, what happened and "
        "what we're doing about it, the v2.1 trial, next quarter's goals and where we can do more. It covers this site only."
    )
    sb = site_bridge(ctx.analysis, s)
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.plotly_chart(
            bridge_chart(
                sb, [TONE[tone(t)] for _ in sb["steps"]], "Since go-live: business case to delivered", start="Business case", height=320
            ),
            width="stretch",
            config=PLOT,
        )
    with right:
        st.markdown(
            stat("Delivered since go-live", usd(sb["actual"]), f"{sb['actual'] / sb['target']:.0%} of the business case"),
            unsafe_allow_html=True,
        )
        st.download_button(
            "Download the renewal pack",
            data=renewal_pack_pdf(ctx.costs, ctx.scenario, s),
            file_name=f"renewal-pack-{C.SITES[s]['name'].lower().replace(' ', '-')}.pdf",
            mime="application/pdf",
            type="primary",
            icon=":material/download:",
            on_click="ignore",
            width="stretch",
            key=f"pack_{s}",
        )
        st.caption("Two pages, customer-facing. Built from the same computed results as this page, through fixed templates.")

    st.markdown(section("The checks behind the diagnosis"), unsafe_allow_html=True)
    g, w = ctx.day[ctx.day["site"] == s], ctx.week[ctx.week["site"] == s]
    st.plotly_chart(checks_grid(g, w, t), width="stretch", config=PLOT)
    st.caption(
        "Dotted red lines are alert limits. Each check points at a different owner: the sensor, the model, the heater, the pump, "
        "or cleaning safety."
    )
    st.plotly_chart(site_savings(w, t), width="stretch", config=PLOT)
