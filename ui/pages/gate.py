"""Upgrade gate: per-site and per-product release decisions, exact safety bounds, and the stages to every line."""

from __future__ import annotations

import numpy as np
import streamlit as st

from shm import config as C
from shm.gate import upper_bound
from shm.simulate import day_to_date

from ..charts import replay_bars, split_timeline
from ..components import callout, esc, fdate, fdate_y, heading, md, section, site_label, table, usd
from ..state import Ctx

PLOT = {"displayModeBar": False}


def render(ctx: Ctx) -> None:
    names = list(C.MODELS)[::-1]
    st.markdown(
        heading(
            "Upgrade gate",
            "Each candidate replays the last six weeks in shadow mode, with its unfamiliar-product guard on, "
            "next to what production actually did. A model ships only where it passes, product by product.",
        ),
        unsafe_allow_html=True,
    )
    rel = [[esc(site_label(s))] + [esc(ctx.gates[m]["sites"].set_index("site").loc[s, "verdict"]) for m in names] for s in C.SITES]
    rel.append(["Fleet release"] + [esc(ctx.gates[m]["fleet"]["release"]) for m in names])
    st.markdown(table(["Site", *names], rel, [22, 39, 39], total=True), unsafe_allow_html=True)
    st.plotly_chart(split_timeline(), width="stretch", config=PLOT)

    cand = st.segmented_control(
        "Candidate model",
        names,
        required=True,
        key="cand",
        format_func=lambda m: f"{m}, built {fdate_y(C.MODELS[m]['built'])}",
    )
    gt, gp, gf = ctx.gates[cand]["sites"], ctx.gates[cand]["products"], ctx.gates[cand]["fleet"]
    w0, w1 = day_to_date((C.REPLAY_WEEKS[0] - 1) * 7), day_to_date(C.REPLAY_WEEKS[1] * 7 - 1)
    st.markdown(section(f"{cand} in the shadow replay, {fdate(w0)} to {fdate(w1)}"), unsafe_allow_html=True)
    st.markdown(
        table(
            [
                "Site",
                "Steps",
                "Handed to the timer",
                "Early calls",
                "95% upper bound",
                "Minutes saved per clean",
                "Extra savings per week (95% interval)",
                "Verdict",
            ],
            [
                [
                    esc(site_label(r.site)),
                    f"{r.decisions}",
                    f"{r.abstained}",
                    f"{r.early_cand} of {r.decided}",
                    f"{r.early_rate_hi:.1%}",
                    f"{r.mins_base:.1f} → {r.mins_cand:.1f}",
                    esc(f"{usd(r.diff_week)} ({usd(r.diff_week_lo)} to {usd(r.diff_week_hi)})"),
                    f"<b>{esc(r.verdict)}</b>",
                ]
                for r in gt.itertuples()
            ],
            [15, 7, 9, 9, 9, 11, 18, 22],
            numeric=[1, 2, 3, 4, 5],
        ),
        unsafe_allow_html=True,
    )

    n_min = int(gt["decided"].min())
    if gf["ok"]:
        text = (
            f"<b>Safety across the fleet:</b> {gf['early']} early calls in {gf['decided']:,} steps {cand} decided. The one-sided 95% "
            f"upper bound on its early-call rate is <b>{gf['upper']:.2%}</b>, under the {C.EARLY_LIMIT:.1%} limit."
        )
    else:
        text = (
            f"<b>Safety across the fleet:</b> {gf['early']} early calls in {gf['decided']:,} steps. The 95% upper bound is "
            f"<b>{gf['upper']:.2%}</b>, over the {C.EARLY_LIMIT:.1%} limit."
        )
    text += (
        f"<br><span class='muted'>One site can't prove this on its own: zero early calls in {n_min} steps still allows a true rate of "
        f"up to {upper_bound(0, n_min):.1%}. A site needs about {gf['steps_to_prove']} clean steps to prove {C.EARLY_LIMIT:.1%} by "
        "itself, so the trial keeps counting until it gets there.</span>"
    )
    st.markdown(callout(text, "inputs" if gf["ok"] else "safety"), unsafe_allow_html=True)
    raw = gf["early_raw"]
    if raw > gf["early"]:
        top = gp.loc[gp["early_raw"].idxmax()]
        share = "all" if int(top["early_raw"]) == raw else "mostly"
        st.markdown(
            callout(
                f"<b>Without the guard, {cand} would have made {raw} early calls</b>, {share} on {esc(top['product'])} at "
                f"{esc(C.SITES[top['site']]['name'])}: a product it never saw in training. The guard recognized it and handed those "
                "steps back to the timer recipe. Safe, but no savings on that product until a model is trained on it.",
                "plant",
            ),
            unsafe_allow_html=True,
        )
    else:
        st.markdown(callout(f"The guard didn't need to step in: {cand} has seen every product in the replay."), unsafe_allow_html=True)

    with st.expander("Results by product"):
        st.markdown(
            table(
                [
                    "Site",
                    "Product",
                    "Steps",
                    "Handed to the timer",
                    "Early calls, guard on",
                    "Early calls, guard off",
                    "95% upper bound",
                    "Status",
                ],
                [
                    [
                        esc(C.SITES[r.site]["name"]),
                        esc(r.product),
                        f"{r.steps}",
                        f"{r.abstained}",
                        f"{r.early}",
                        f"{r.early_raw}",
                        f"{r.early_rate_hi:.1%}" if r.decided else "n/a",
                        esc(r.status),
                    ]
                    for r in gp.itertuples()
                ],
                [10, 14, 8, 11, 12, 12, 10, 23],
                numeric=[2, 3, 4, 5, 6],
            ),
            unsafe_allow_html=True,
        )
        st.caption(
            "Per-product bounds are wide because each product has fewer steps. That's why approval is per product, and why the "
            "trial adds validation swabs."
        )

    st.markdown(section("From replay to every line"), unsafe_allow_html=True)
    st.markdown(
        table(
            ["Stage", "Scope", "Passes when", "Rolls back if"],
            [
                [
                    "<b>1. Shadow replay</b>",
                    "The last 6 weeks of recorded data, every site and product",
                    esc(
                        f"Early calls at most {C.EARLY_LIMIT:.1%} at each site and under a {C.EARLY_LIMIT:.1%} fleet bound; savings within "
                        f"{C.NONINF_MARGIN:.0%} of today or better; new products stay on the timer"
                    ),
                    "Nothing is live yet",
                ],
                [
                    "<b>2. Trial</b>",
                    f"One line per site, {C.CANARY_DAYS // 7} weeks",
                    "No verified early calls; savings at or above today; a validation swab on each product",
                    esc(
                        f"Any verified early call; savings below today three days running; the guard abstaining on more than "
                        f"{C.CANARY_MAX_ABSTAIN:.0%} of steps"
                    ),
                ],
                [
                    "<b>3. Full rollout</b>",
                    "Every line at the site",
                    esc(
                        f"Checks stay green; about {gf['steps_to_prove']} clean steps prove the {C.EARLY_LIMIT:.1%} limit for the site on its own"
                    ),
                    "Any check fires: early calls, sensor zero, unfamiliar products, temperature, flow",
                ],
            ],
            [16, 22, 34, 28],
        ),
        unsafe_allow_html=True,
    )
    st.plotly_chart(replay_bars(gt, cand), width="stretch", config=PLOT)

    mdl = ctx.fleet.models[cand]
    lo, hi = mdl.signature_seen
    new_prod = next(p["name"] for p in C.SITES["C"]["products"] if "from_day" in p)
    with st.expander(f"Model card: {cand}"):
        st.markdown(
            md(
                f"- **Physics core:** fits the washout curve to the first {C.FIT_WINDOW_S // 60} minutes of each step, after subtracting the "
                "sensor zero read on fresh water at the start of the cycle.\n"
                f"- **Learned part:** the sensor's response to each product, from its spectral signature. Trained on weeks {mdl.fit_weeks[0]} "
                f"to {mdl.fit_weeks[1]} ({mdl.n_fit:,} steps); signatures seen: {lo:.2f} to {hi:.2f}.\n"
                f"- **Safety margin:** +{np.exp(mdl.margin) - 1:.1%} on the predicted clean time, set on weeks {mdl.calib_weeks[0]} to "
                f"{mdl.calib_weeks[1]} ({mdl.n_calib} held-out steps): the 99.9th percentile of the prediction error plus a buffer.\n"
                f"- **Guard:** abstains when a signature is more than {C.GUARD_DISTANCE:.2f} from everything in training. A margin calibrated "
                "on familiar products says nothing about a new one.\n"
                f"- **{new_prod}** (signature about 1.45): learned sensor response {mdl.sensor_gain([1.45])[0]:.2f} (true value in the "
                f"simulation: 0.40); distance to training data {mdl.distance([1.45])[0]:.2f}."
            )
        )
