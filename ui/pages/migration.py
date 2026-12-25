"""Migration: moving every site from the v1 edge rule to v2.1 without disrupting production."""

from __future__ import annotations

import numpy as np
import streamlit as st

from shm import config as C

from ..charts import parity_box
from ..components import esc, fdate, fdate_y, heading, pill, section, site_label, table
from ..state import Ctx, config_hash, edge_timing

PLOT = {"displayModeBar": False}
WHY = {
    "healthy": "v1 waits for a stricter reading, then adds a fixed 30 seconds.",
    "sensor": "v1 reads the drifted sensor zero as residue, so it waits longer.",
    "inputs": "v1 under-reads the new product and ends it too early; v2.1 waits until it's clean.",
    "plant": "Both slow down with the washout; v1 also waits for a stricter reading.",
    "heating": "Both slow down with the caustic washout; v1 also waits for a stricter reading.",
    "safety": "v1 under-reads the new product and ends it too early; v2.1 hands it to the timer.",
}


def _early(v: float, truth: float) -> str:
    return f"{v:.1f} min" + (" <b style='color:#A3361F'>early</b>" if v < truth else "")


def render(ctx: Ctx) -> None:
    m21, m20 = ctx.fleet.models["v2.1"], ctx.fleet.models["v2.0"]
    v1_ms, v2_ms = edge_timing()
    h21 = config_hash(m21)
    st.markdown(
        heading(
            "Migration",
            "Moving every site from v1, the rule running on the edge since go-live, to v2.1. Nothing switches until "
            "the two models agree where nothing changed, differ only where v2.1 is right, and every failure has a safe answer.",
        ),
        unsafe_allow_html=True,
    )
    c1, c2 = st.columns(2, gap="medium")
    c1.markdown(
        "<div class='card'><h4>v1: edge rule, live since go-live</h4><ul>"
        f"<li>Reads the sensor every {C.DT_S} seconds and the PLC step signal.</li>"
        f"<li>Ends a step once the smoothed reading stays under {C.LEGACY['threshold']} for {C.LEGACY['hold_samples'] * C.DT_S} seconds, "
        f"then adds {C.LEGACY['margin_s']} seconds.</li>"
        "<li>Trusts the raw reading, so it can't tell when the sensor or the product has changed.</li>"
        f"<li>{v1_ms:.2f} ms per decision on this server.</li></ul></div>",
        unsafe_allow_html=True,
    )
    c2.markdown(
        "<div class='card'><h4>v2.1: physics first, the candidate</h4><ul>"
        f"<li>Reads the same, plus {C.KNOWN_STATE_SAMPLES * C.DT_S} seconds of fresh water at the start of each cycle.</li>"
        f"<li>Fits the washout curve to the first {C.FIT_WINDOW_S // 60} minutes, corrects for the sensor zero and the product, then adds a "
        f"+{np.exp(m21.margin) - 1:.1%} safety margin.</li>"
        "<li>Abstains on products it hasn't seen, and the timer recipe runs.</li>"
        f"<li>{v2_ms:.2f} ms per decision on this server.</li>"
        f"<li>Config {h21}: trained on weeks {m21.fit_weeks[0]} to {m21.fit_weeks[1]}, calibrated on weeks {m21.calib_weeks[0]} and "
        f"{m21.calib_weeks[1]}, built {fdate_y(C.MODELS['v2.1']['built'])}.</li></ul></div>",
        unsafe_allow_html=True,
    )

    st.markdown(section("Readiness checks"), unsafe_allow_html=True)
    g21 = ctx.gates["v2.1"]
    ready, check = pill("Ready", "healthy"), pill("Check on the gateway", "plant")
    st.markdown(
        table(
            ["Check", "Status", "Detail"],
            [
                [
                    "<b>Inputs</b>",
                    ready,
                    esc(
                        f"v2.1 needs one input v1 doesn't: {C.KNOWN_STATE_SAMPLES * C.DT_S} seconds of fresh water at the start "
                        "of each cycle. All four sites record it."
                    ),
                ],
                [
                    "<b>Decision parity</b>",
                    ready,
                    "On the same cycles, the two models agree where nothing changed and differ where v1 is fooled.",
                ],
                [
                    "<b>Timing</b>",
                    check,
                    esc(
                        f"{v2_ms:.1f} ms per decision on this server, against a {C.DT_S}-second sensor interval. Measure again "
                        "on the gateway hardware during the trial."
                    ),
                ],
                ["<b>Missing or stale data</b>", ready, "Any missing input sends the step or the whole cycle to the timer recipe."],
                ["<b>Fallback</b>", ready, "The timer recipe is always there, and v2.1 can't run a step longer than the timer."],
                [
                    "<b>Traceability</b>",
                    ready,
                    esc(f"Every decision logs the model version (v2.1, config {h21}), its inputs and, when it abstains, the reason."),
                ],
                [
                    "<b>Safety and savings</b>",
                    ready if g21["sites"]["passes"].all() else pill("Blocked", "sensor"),
                    esc(f"Upgrade gate: {g21['fleet']['release'].lower()}."),
                ],
            ],
            [20, 18, 62],
        ),
        unsafe_allow_html=True,
    )

    st.markdown(section("Same cycles, both models"), unsafe_allow_html=True)
    r = ctx.fleet.dec[ctx.fleet.dec["week"].between(*C.REPLAY_WEEKS)].copy()
    r["gap"] = r["v2.1_min"] - r["v1_min"]
    rows = []
    for s in C.SITES:
        gg = r[r["site"] == s]
        by = gg.groupby("product")["gap"].median()
        big = by.abs().idxmax()
        rows.append(
            [
                esc(site_label(s)),
                f"{len(gg)}",
                f"{(gg['gap'].abs() <= 1).mean():.0%}",
                f"{gg['gap'].median():+.1f}",
                esc(f"{big}, {by[big]:+.1f} min"),
                esc(WHY[ctx.tri[s]["cause"]]),
            ]
        )
    st.markdown(
        table(
            ["Site", "Steps compared", "Same call, within 1 minute", "Median gap, v2.1 minus v1 (min)", "Biggest gap", "Why"],
            rows,
            [17, 10, 12, 13, 16, 32],
            numeric=[1, 2, 3],
        ),
        unsafe_allow_html=True,
    )
    st.plotly_chart(parity_box(r, ctx.tri), width="stretch", config=PLOT)

    st.markdown(section("When the model can't confidently decide"), unsafe_allow_html=True)
    new_prod = next(p["name"] for p in C.SITES["C"]["products"] if "from_day" in p)
    nect = ctx.fleet.dec[
        (ctx.fleet.dec["site"] == "C") & (ctx.fleet.dec["product"] == new_prod) & ctx.fleet.dec["week"].between(*C.REPLAY_WEEKS)
    ]
    if nect.empty:
        st.info(f"Site C's {new_prod} story is switched off while a fault test runs there. Reset the fault to see it.")
    else:
        cyc0 = ctx.fleet.dec[ctx.fleet.dec["cycle_id"] == nect["cycle_id"].min()].set_index("phase")
        sig = float(cyc0["signature"].iloc[0])
        st.markdown(
            f"v2.0 never saw {esc(new_prod)}. On this Site C cycle from {fdate(cyc0['date'].iloc[0])}, the spectral signature "
            f"({sig:.2f}) is {float(m20.distance([sig])[0]):.2f} away from anything in v2.0's training data. The guard's limit is "
            f"{C.GUARD_DISTANCE:.2f}.",
            unsafe_allow_html=True,
        )
        st.markdown(
            table(
                ["Step", "Actually clean", "v1 rule", "v2.0, no guard", "v2.0 with the guard", "v2.1"],
                [
                    [
                        esc(C.PHASE_LABEL[ph]),
                        f"{x['t_true']:.1f} min",
                        _early(x["v1_min"], x["t_true"]),
                        _early(x["v2.0_raw_min"], x["t_true"]),
                        f"Abstains: timer, {x['v2.0_min']:.0f} min" if x["v2.0_abstain"] else _early(x["v2.0_min"], x["t_true"]),
                        _early(x["v2.1_min"], x["t_true"]),
                    ]
                    for ph, x in cyc0.iterrows()
                ],
                [14, 14, 16, 16, 22, 18],
            ),
            unsafe_allow_html=True,
        )
        st.caption(
            "Without the guard, v2.0 calls every step early. With it, v2.0 abstains and the plant's validated timer recipe runs: safe, but "
            "no savings. v2.1 was trained on the nectar, so it decides, and it decides safely."
        )

    st.markdown(section("Failure modes"), unsafe_allow_html=True)
    st.markdown(
        table(
            ["Situation", "What the edge does", "Alert", "Who acts"],
            [
                ["Sensor stops sending for 30 seconds", "Finishes the step on the timer recipe", "Immediately", "Field engineer"],
                [
                    "Fresh-water reading missing at cycle start",
                    "Runs the whole cycle on the timer recipe, since it can't correct the sensor zero",
                    "Immediately",
                    "Field engineer",
                ],
                [
                    "PLC step signal missing",
                    "Runs the whole cycle on the timer recipe, since it can't tell which step is running",
                    "Immediately",
                    "Plant controls engineer",
                ],
                [
                    "Decision not ready at the 2-minute mark",
                    "Finishes the step on the timer recipe",
                    "Logged; alert if it repeats",
                    "Laminar engineering",
                ],
                [
                    "Gateway loses its network connection",
                    "Keeps deciding locally, buffers data and syncs when it's back",
                    "After 15 minutes offline",
                    "Laminar support",
                ],
                ["Unfamiliar product", "The guard abstains and the timer recipe runs", "Immediately", "Technical Customer Success"],
                [
                    "Model update fails mid-install",
                    "The previous version keeps running and the update rolls back",
                    "Immediately",
                    "Laminar engineering",
                ],
            ],
            [26, 40, 16, 18],
        ),
        unsafe_allow_html=True,
    )
    st.caption("One rule behind all of them: when the model can't decide confidently, the plant's validated timer recipe runs.")
