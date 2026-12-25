"""Site handover: how to take over a site. The process, the signals and where they come from, the validation record, and
what to settle with the plant engineer."""

from __future__ import annotations

import streamlit as st

from shm.handover import handover

from ..components import esc, fdate, heading, pill, section, site_label, table
from ..state import Ctx
from ..theme import tone


def render(ctx: Ctx) -> None:
    s, t = ctx.site, ctx.tri[ctx.site]
    h = handover(ctx.analysis, ctx.fleet, s)
    st.markdown(
        heading(
            f"{site_label(s)}: handover",
            "What deployment and applications engineering hand over, the signals behind every check, "
            "the validation record, and what to settle with the plant engineer.",
        ),
        unsafe_allow_html=True,
    )

    st.markdown(section("Questions for the plant engineer"), unsafe_allow_html=True)
    items = "".join(f"<li>{esc(q)}</li>" for q in h["questions"])
    standing = "".join(f"<li>{esc(q)}</li>" for q in h["standing"])
    st.markdown(
        f"<div class='ask'><div class='subhead'>From what the monitor saw at {esc(site_label(s))}</div><ol>{items}</ol>"
        f"<div class='subhead' style='margin-top:0.7rem'>Standing questions for every site</div><ol class='muted'>{standing}</ol></div>",
        unsafe_allow_html=True,
    )

    st.markdown(section("The process"), unsafe_allow_html=True)
    st.markdown(
        table(["", ""], [[f"<b>{esc(k)}</b>", esc(v)] for k, v in h["profile"]], [24, 76]).replace(
            "<thead><tr><th class=''></th><th class=''></th></tr></thead>", ""
        ),
        unsafe_allow_html=True,
    )

    st.markdown(section("Signals and where they come from"), unsafe_allow_html=True)
    key = tone(t)
    rows = [
        [
            f"<b>{esc(x['signal'])}</b>",
            f"<code class='tag'>{esc(x['tag']).replace('.', '.<wbr>')}</code>",
            esc(x["source"]),
            esc(x["every"]),
            esc(x["used_for"]),
            pill(x["status"], key if x["abnormal"] else "healthy"),
        ]
        for x in h["signals"]
    ]
    st.markdown(
        table(["Signal", "Historian tag", "Source", "Every", "Used for", "Today"], rows, [13, 23, 16, 8, 25, 15]), unsafe_allow_html=True
    )
    st.caption(
        "Tag names follow the site's historian naming. Each check reads one or two of these, so a stale or missing tag names "
        "the check it breaks."
    )

    st.markdown(section("Validation record"), unsafe_allow_html=True)
    vrows = []
    for v in h["validation"]:
        swabs = f"{v['swabs']}" + (f", {len(v['failed'])} failed ({', '.join(fdate(d) for d in v['failed'])})" if v["failed"] else "")
        vrows.append(
            [
                f"<b>{esc(v['product'])}</b>",
                esc(fdate(v["since"])),
                esc(swabs),
                f"{esc(fdate(v['last']))} {pill('Pass' if v['last_ok'] else 'Fail', 'healthy' if v['last_ok'] else 'safety')}",
                f"{v['steps_since']}",
                f"<b>{esc(fdate(v['due']))}</b>",
                esc(v["why"]),
            ]
        )
    st.markdown(
        table(
            ["Product", "Running since", "Swabs", "Last swab", "Steps since", "Next due", "Why then"],
            vrows,
            [15, 11, 17, 15, 9, 10, 23],
            numeric=[4],
        ),
        unsafe_allow_html=True,
    )
    st.caption(
        "Swabs run every four weeks per product from its first clean, and pass only if that clean was actually clean. A fix, a trial or a "
        "safety issue brings the next one forward."
    )

    st.markdown(section("Who to talk to"), unsafe_allow_html=True)
    st.markdown(table(["Role", "For"], [[f"<b>{esc(r)}</b>", esc(w)] for r, w in h["roles"]], [24, 76]), unsafe_allow_html=True)
