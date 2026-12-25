"""Customer note: templates own the substance; the AI may only rewrite it, and three checks guard the draft."""

from __future__ import annotations

import streamlit as st

from shm import config as C
from shm.notes import FACT_LABELS, template_note

from ..components import checks_list, esc, fdate, heading, table
from ..state import Ctx, resolve_draft, rewrite_note


def render(ctx: Ctx) -> None:
    s, t = ctx.site, ctx.tri[ctx.site]
    facts = t["facts"]
    st.markdown(
        heading(
            "Customer note",
            f"The weekly note to {C.SITES[s]['name']}'s plant team. The template states the diagnosis, the "
            "evidence, the recommendation, what the plant needs to do, the value and what we'll still confirm.",
        ),
        unsafe_allow_html=True,
    )
    key = f"note_{s}_{ctx.costs}_{ctx.scenario}"
    template = template_note(t["cause"], facts)
    left, right = st.columns([3, 2], gap="large")
    with left:
        week = fdate(ctx.as_of).replace(" ", "\u00a0")  # keeps "Dec 20" on one line
        st.markdown(f"**To:** {C.SITES[s]['name']} plant team &nbsp;&nbsp; **Subject:** CIP savings, week ending {week}")
        if ctx.api_key:
            st.button("Rewrite with AI", type="primary", on_click=rewrite_note, args=(key, t["cause"], facts, ctx.api_key), key=f"ai_{key}")
        state = st.session_state.get(key) or {}
        note, source, res = resolve_draft(state, template, facts, ctx.api_key, "note")
        paras = "".join(f"<p>{esc(p).replace(chr(10), '<br>')}</p>" for p in note.strip().split("\n\n") if p.strip())
        st.markdown(f"<div class='note'>{paras}</div>", unsafe_allow_html=True)
        st.caption(source)
        st.markdown(checks_list(res), unsafe_allow_html=True)
        if state.get("text") and not state.get("ok"):
            with st.expander("See the rejected AI draft"):
                st.text(state["text"])
    with right:
        st.markdown("**The only numbers the note may use**")
        st.markdown(
            table(["Fact", "Value"], [[esc(FACT_LABELS.get(k, k)), esc(v)] for k, v in facts.items()], [55, 45]), unsafe_allow_html=True
        )
        st.caption("Computed by the pipeline. Code rejects any draft that adds a number, drops one or makes an absolute claim.")
