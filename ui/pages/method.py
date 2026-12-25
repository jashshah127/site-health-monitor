"""How it works: product, data and AI in one place."""

from __future__ import annotations

import streamlit as st

from shm import config as C

from ..components import heading, md, table
from ..state import Ctx

DIAGRAM = """
digraph G {
  rankdir=LR; bgcolor="transparent"; nodesep=0.28; ranksep=0.38;
  node [shape=box, style="filled", fillcolor="#FFFFFF", color="#B9C3C9", fontname="Helvetica", fontsize=11, margin="0.14,0.06"];
  edge [color="#8A969E", arrowsize=0.7];
  sensor [label="Inline spectral sensor\\nevery 5 s"]; plant [label="Plant data\\nflow, temperature,\\nconductivity, PLC step"];
  truth [label="Ground truth\\nswabs, validation runs"];
  seg [label="Split cycles\\ninto steps"]; zero [label="Read the sensor zero\\non fresh water"];
  fit [label="Fit the washout curve\\nfirst 2 minutes"]; guard [label="Unfamiliar-product guard\\nabstain: timer runs"];
  call [label="Endpoint call\\nv1 rule or v2.1", color="#1C2A33", penwidth=1.4];
  ledger [label="Savings ledger\\ndirect and capacity"]; drift [label="Five checks\\nsafety, sensor, inputs,\\nheating, plant"];
  gate [label="Upgrade gate\\nreplay, trial, rollout", color="#1C2A33", penwidth=1.4];
  note [label="Customer note\\ntemplate facts, AI words"]; brief [label="Exec summary\\none-page PDF"]; plan [label="Renewal plan\\nowners and dates"];
  sensor -> seg; plant -> seg; seg -> zero -> fit -> guard -> call -> ledger;
  zero -> drift; plant -> drift; truth -> drift; truth -> gate; call -> gate;
  ledger -> brief; drift -> brief; gate -> brief; drift -> note; ledger -> note; drift -> plan; ledger -> plan;
}"""


def render(ctx: Ctx) -> None:
    st.markdown(
        heading("How it works", "From the sensor to the renewal: what the product does, the data behind it and where the AI fits."),
        unsafe_allow_html=True,
    )
    st.graphviz_chart(DIAGRAM, width="stretch")
    n_cycles = len(ctx.fleet.cycles)
    n_readings = int(n_cycles * (sum(C.FIXED_MIN.values()) * 60 / C.DT_S + len(C.PHASES) + C.KNOWN_STATE_SAMPLES))
    c1, c2, c3 = st.columns(3, gap="large")
    with c1:
        st.markdown("#### Product")
        st.markdown(
            md(
                "**The problem.** After go-live, value leaks quietly. A fouled sensor, a new product or a worn pump: the model keeps running, "
                "nobody sees an error, and the customer sees a smaller number at renewal.\n\n"
                "**Who it serves.** Leadership gets a one-page summary they can forward. Technical Customer Success gets the fleet, each site's "
                "diagnosis and a renewal plan with owners and dates. The plant manager gets a note they can read in a minute. Engineering gets a "
                "migration checklist and a release gate.\n\n"
                "**What success looks like.** North star: share of the business case delivered, with direct savings and capacity reported "
                f"separately. Guardrail: early calls at or under {C.EARLY_LIMIT:.1%}, always. Speed: days from drift to alert and from alert to "
                "fix. Every model change ships through the gate.\n\n"
                "**Try it.** The sidebar injects any of four faults at any site, after the models were built. The monitor isn't told which; it "
                "has to find it, and every page recomputes."
            )
        )
    with c2:
        st.markdown("#### Data")
        st.markdown(
            md(
                f"**Sources.** The inline spectral sensor every {C.DT_S} seconds; plant data for flow, temperature, conductivity and the PLC "
                "step; and ground truth from lab swabs and validation runs.\n\n"
                "**Physics.** Residue washes out on an exponential curve set by pipe volume over flow. Conductivity follows the caustic: it rises "
                "in the wash and falls on the same curve in the final rinse. A caustic wash colder than its controller band washes out more slowly.\n\n"
                "**Five checks.** Verified early calls, sensor zero against 0, product signatures against the normal range, caustic temperature "
                "against its setpoint, and washout time against flow. Each one points at a different owner, so the alert says who acts.\n\n"
                "**Ledger.** Every cycle is compared only with its own timer recipe, and an early call saves nothing.\n\n"
                f"**This demo.** {len(C.SITES)} sites, {C.N_WEEKS} weeks, {n_cycles:,} cycles, {len(ctx.fleet.dec):,} endpoint calls and about "
                f"{n_readings / 1e6:.1f} million sensor readings, all simulated. The true residue is known here; in a plant it comes from swabs "
                "and validation runs against the plant's own acceptance criteria."
            )
        )
    with c3:
        st.markdown("#### AI")
        st.markdown(
            md(
                "**v1, live on the edge.** Ends a step when the smoothed reading stays under a threshold, plus a margin. Robust, but it trusts "
                "the raw reading.\n\n"
                "**v2.1, physics first.** Removes the sensor zero before the model sees the data, so drift it never trained on can't fool it. "
                "Machine learning covers only what physics can't know: the sensor's response to each product. A conformal safety margin, set on "
                "held-out weeks, keeps early calls rare.\n\n"
                "**The guard.** That margin only covers products it was calibrated on. Anything unfamiliar makes v2.1 abstain, and the timer "
                "recipe runs until the product has its own data.\n\n"
                "**The gate.** Chronological splits, a shadow replay per site and product, an exact upper bound on the early-call rate, a "
                "non-inferiority test on savings, then a trial with rollback.\n\n"
                "**The words.** Templates own every fact, recommendation and caveat. Claude may only rewrite them, and code rejects a draft that "
                "adds a number, drops one or makes an absolute claim."
            )
        )
    with st.expander("Assumptions"):
        st.markdown(
            table(
                ["Item", "Value"],
                [
                    ["Timer recipe", ", ".join(f"{C.PHASE_LABEL[p].lower()} {C.FIXED_MIN[p]:.0f} min" for p in C.PHASES)],
                    ["Temperature setpoints", ", ".join(f"{C.PHASE_LABEL[p].lower()} {C.TEMP_SET[p]:.0f}°C" for p in C.PHASES)],
                    ["Cleaning cycles", f"{C.CYCLES_PER_DAY} a day per site"],
                    ["Rinse flow at full speed", f"{C.NOMINAL_FLOW_M3H:.0f} m³ per hour"],
                    ["Clean threshold", f"residue index under {C.CLEAN_THRESHOLD:.1f}"],
                    ["Guard", f"abstain when a signature is more than {C.GUARD_DISTANCE:.2f} from all training data"],
                    ["Business case", f"{C.BUSINESS_CASE_FACTOR:.0%} of weeks 1 to 8 savings, at the current cost assumptions"],
                ],
                [35, 65],
            ),
            unsafe_allow_html=True,
        )
