"""Fleet: every site at a glance, and a ledger that traces every dollar."""

from __future__ import annotations

import streamlit as st

from shm import config as C
from shm.expansion import expansion
from shm.monitor import ledger, round_to_total

from ..charts import target_chart
from ..components import esc, heading, md, section, site_label, site_tile, table, usd
from ..state import Ctx, cost_dict, open_site


def render(ctx: Ctx) -> None:
    st.markdown(
        heading("Fleet", "Every site against its business case. Gray means normal; color means something needs action."),
        unsafe_allow_html=True,
    )
    for col, s in zip(st.columns(4, gap="small"), C.SITES, strict=False):
        with col:
            w = ctx.week[ctx.week["site"] == s]
            st.markdown(site_tile(s, ctx.tri[s], w["delivered"].tolist()), unsafe_allow_html=True)
            st.button(f"Open {C.SITES[s]['name']}", key=f"open_{s}", on_click=open_site, args=(s,), width="stretch")
    st.plotly_chart(target_chart(ctx.week, ctx.tri, 410), width="stretch", config={"displayModeBar": False})

    st.markdown(section("How the savings add up"), unsafe_allow_html=True)
    costs = cost_dict(ctx.costs)
    L = ledger(ctx.fleet.dec, costs, C.AS_OF_DAY - 27, C.AS_OF_DAY)
    dir_r, cap_r = round_to_total(L["direct_usd"]), round_to_total(L["capacity_usd"])
    tot_r = [a + b for a, b in zip(dir_r, cap_r, strict=False)]
    direct, capacity, total = sum(dir_r), sum(cap_r), sum(tot_r)
    st.markdown(
        md(
            f"The last 4 weeks, with every cleaning step compared against that cycle's own timer recipe. **{usd(direct)}** of the "
            f"{usd(total)} is direct savings: water, chemicals and heat. The other **{usd(capacity)}** is line time valued at "
            f"${costs['line_usd_per_min']:,.2f} a minute, which only counts if the plant uses the time. An early call saves nothing: "
            "savings only count on cleans that were actually clean."
        )
    )
    rows = [
        [
            esc(site_label(r.site)),
            f"{r.cleans}",
            f"{r.timer_min:.0f} → {r.actual_min:.1f}",
            f"{r.saved_min:.1f}",
            f"{r.line_hours:.1f}",
            f"{r.water_m3:,.0f}",
            f"<b>{esc(usd(d))}</b>",
            esc(usd(c)),
            f"<b>{esc(usd(tv))}</b>",
        ]
        for r, d, c, tv in zip(L.itertuples(), dir_r, cap_r, tot_r, strict=False)
    ]
    rows.append(
        [
            "All sites",
            f"{int(L['cleans'].sum())}",
            "",
            f"{(L['saved_min'] * L['cleans']).sum() / L['cleans'].sum():.1f}",
            f"{L['line_hours'].sum():.1f}",
            f"{L['water_m3'].sum():,.0f}",
            esc(usd(direct)),
            esc(usd(capacity)),
            esc(usd(total)),
        ]
    )
    st.markdown(
        table(
            [
                "Site",
                "Cleans",
                "Minutes per clean, timer → actual",
                "Minutes saved per clean",
                "Line hours recovered",
                "Water saved, m³",
                "Direct savings",
                "Capacity value",
                "Total",
            ],
            rows,
            [16, 7, 14, 10, 10, 9, 11, 11, 12],
            numeric=[1, 2, 3, 4, 5, 6, 7, 8],
            total=True,
        ),
        unsafe_allow_html=True,
    )
    with st.expander("How this ledger reconciles against real plant data"):
        st.markdown(
            md(
                "- **Baseline:** the plant's own validated timer recipe for that circuit and product, so product mix and cycle volume can't "
                "inflate the number: every cycle is compared only with itself.\n"
                "- **Minutes:** step start and end times from the PLC logs, not from the model.\n"
                "- **Water and chemicals:** flow meters and dosing logs; **prices** from the contract, fixed for the period.\n"
                "- **Capacity:** counted only where production records show the recovered time was used.\n"
                "- **Sign-off:** a monthly statement the plant's finance team agrees to, so the renewal case is already settled."
            )
        )
    render_expansion(ctx)


def render_expansion(ctx: Ctx) -> None:
    rows = expansion(ctx.analysis, ctx.fleet)
    years = [1000 * k for k in round_to_total(r["potential_year"] / 1000 for r in rows)]  # thousands that add up to the total
    cashes = [1000 * k for k in round_to_total(r["cash_year"] / 1000 for r in rows)]
    year, cash = sum(years), sum(cashes)
    st.markdown(section("Where to expand"), unsafe_allow_html=True)
    st.markdown(
        md(
            f"Laminar covers one CIP circuit at each site. The other {sum(r['open'] for r in rows)} still run on fixed timers: about "
            f"**{usd(year)} a year** at {C.CIRCUIT_FACTOR:.0%} of each site's proven business case per circuit, "
            f"{usd(cash)} of it in water, chemicals and heat. Fix first, then grow: a site with an open issue isn't the place "
            "to sell more."
        )
    )
    body = [
        [
            esc(site_label(r["site"])),
            f"{r['circuits']}",
            f"{r['open']}",
            esc(usd(r["per_circuit_week"])),
            f"<b>{esc(usd(y))}</b>",
            esc(usd(c)),
            esc(r["when"]),
        ]
        for r, y, c in zip(rows, years, cashes, strict=True)
    ]
    body.append(
        [
            "All sites",
            f"{sum(r['circuits'] for r in rows)}",
            f"{sum(r['open'] for r in rows)}",
            "",
            esc(usd(year)),
            esc(usd(cash)),
            "",
        ]
    )
    st.markdown(
        table(
            ["Site", "CIP circuits", "On timers", "Per circuit, per week", "Potential per year", "Of which cash", "When to raise it"],
            body,
            [18, 9, 9, 13, 14, 12, 25],
            numeric=[1, 2, 3, 4, 5],
            total=True,
        ),
        unsafe_allow_html=True,
    )
