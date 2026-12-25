"""Exec summary: where the fleet stands, in plain words, with the one-page PDF."""

from __future__ import annotations

import streamlit as st

from ..charts import bridge_chart, target_chart
from ..components import esc, fdate_y, heading, md, section, table
from ..state import Ctx, rewrite_exec
from ..theme import TONE, tone


def render(ctx: Ctx) -> None:
    st.markdown(
        heading(
            "Where the fleet stands",
            f"Week ending {fdate_y(ctx.as_of)}, written for leadership. The PDF is this page on one sheet of US Letter.",
        ),
        unsafe_allow_html=True,
    )
    st.markdown(f"<div class='brief'>{esc(ctx.exec_text)}</div>", unsafe_allow_html=True)
    b1, b2, _ = st.columns([1.5, 1.3, 2.2])
    b1.download_button(
        "Download the PDF",
        data=ctx.pdf,
        file_name=ctx.pdf_name,
        mime="application/pdf",
        type="primary",
        icon=":material/download:",
        on_click="ignore",
        width="content",
        key="pdf_page",
    )
    if ctx.api_key:
        b2.button("Rewrite with AI", on_click=rewrite_exec, args=(ctx.exec_key, ctx.brief, ctx.api_key), key="ai_exec")
    st.caption(ctx.exec_source)
    draft = st.session_state.get(ctx.exec_key) or {}
    if draft.get("text") and not draft.get("ok"):
        with st.expander("See the rejected AI draft"):
            st.text(draft["text"])

    bridge = ctx.brief["bridge"]
    st.plotly_chart(
        bridge_chart(
            bridge,
            [TONE[tone(ctx.tri[x["site"]])] for x in bridge["steps"]],
            f"Where the money went, last {bridge['weeks']} weeks: each site's gap to its own business case",
        ),
        width="stretch",
        config={"displayModeBar": False},
    )
    st.markdown(section("Sites"), unsafe_allow_html=True)
    rows = [
        [
            f"<b>{esc(x['name'])}</b><br><span class='muted'>{esc(x['industry'])}</span>",
            f"<span class='pill' style='color:{x['ink']};background:{x['tint']}'>{esc(x['status'])}</span>",
            esc(x["going"]),
            esc(x["doing"]),
            f"<b>{esc(x['worth'])}</b>",
            esc(x["renewal"]),
        ]
        for x in ctx.brief["sites"]
    ]
    st.markdown(
        table(
            ["Site", "Status", "What's going on", "What we're doing", "Worth per week", "Renewal"],
            rows,
            [11, 16, 31, 22, 9, 11],
            numeric=[4],
        ),
        unsafe_allow_html=True,
    )

    st.markdown(section("Decisions needed, most urgent first"), unsafe_allow_html=True)
    st.markdown(md("\n".join(f"{i}. {d}" for i, d in enumerate(ctx.brief["decisions"], start=1))))
    st.plotly_chart(target_chart(ctx.week, ctx.tri, 380), width="stretch", config={"displayModeBar": False})
    st.caption("Target is each site's business case, set at go-live. All savings are simulated.")
