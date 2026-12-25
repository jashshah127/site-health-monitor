"""Renewal pack: the customer-facing document to bring to a site's renewal review.

It covers one site only and never mentions another customer. Everything in it comes from computed results through fixed
templates: savings against the business case, what happened and what we're doing about it, the safety record, the upgrade
trial, goals for next quarter and where Laminar can do more.
"""

from __future__ import annotations

import io
from datetime import timedelta
from typing import Any

from . import config as C
from .bridge import site_bridge
from .brief import date_y
from .expansion import expansion
from .handover import validation_record
from .monitor import ledger
from .pdf import STATUS_TONE, TONE, WIDTH_IN, data_table, document, image, kpi_table, styles, t, waterfall_png, weekly_png
from .renewal import renewal_plan
from .simulate import day_to_date
from .triage import fdate, usd

DETECTED = {
    "sensor": "Monitoring flagged the sensor's zero reading climbing. The model kept every clean on the safe side.",
    "inputs": "Monitoring flagged early calls on {product}, the day it launched: the sensor reads it low. It moved to the timer recipe on {mitigation}.",
    "plant": "Monitoring flagged CIP flow down {flow_down} and slower rinses. The model kept calling endpoints correctly.",
    "heating": "Monitoring flagged the caustic wash running at {temp} against a {setpoint} setpoint.",
    "safety": "Monitoring flagged early calls on {product}: {early_k} of {early_n} cleaning steps called finished too soon.",
}
CAUSE = {
    "sensor": "Since {alert_date}, a fouled sensor window has cut savings. The model failed safe, and cleaning the window at the {shutdown} "
    "shutdown restores about {restore} a week.",
    "inputs": "When {product} launched on {launch}, the sensor read it low and the old rule ended {early_k} cleaning steps too early. We "
    "flagged it the day it launched and moved it to your timer recipe on {mitigation}; v2.1, trained on {product}, recovers about {gain_week} a week.",
    "plant": "Since {flagged}, CIP flow has dropped {flow_down}, most likely pump wear, so every rinse takes longer. Restoring flow is worth "
    "about {restore} a week.",
    "heating": "Since {flagged}, the caustic wash has run at {temp} against a {setpoint} setpoint, so washes take longer. Restoring the "
    "setpoint is worth about {restore} a week.",
    "safety": "Since {product} launched on {launch}, {early_k} of its {early_n} cleaning steps were called finished early. It goes back to "
    "your timer recipe today, and we'll retrain before the model takes it over again.",
    "healthy": "The model is running ahead of plan.",
}


def pack_content(analysis: dict, fleet: Any, site: str) -> dict:
    """Everything the renewal pack says, as data. Rendering is separate so the content can be tested."""
    tri, day, case = analysis["triage"], analysis["day"], analysis["case"][site]
    tr, name = tri[site], C.SITES[site]["name"]
    cause, f = tr["cause"], tr["facts"]
    g = day[day["site"] == site]
    saved, target = float(g["usd"].sum()), case * C.N_WEEKS
    led = ledger(fleet.dec, analysis["costs"], 0, C.AS_OF_DAY).set_index("site").to_dict("index")[site]
    steps_n, early_n = int(g["n"].sum()), int(g["early"].sum())
    gate = analysis["gates"]["v2.1"]["sites"].set_index("site").loc[site]
    plan = renewal_plan(site, tr, day)
    ex = next(r for r in expansion(analysis, fleet) if r["site"] == site)
    renewal, as_of = C.SITES[site]["renewal"], day_to_date(C.AS_OF_DAY)
    vals = {**f, "flagged": fdate(day_to_date(tr["detected"])) if tr["detected"] is not None else ""}

    summary = [
        f"Since go-live on {fdate(day_to_date(0))}, Laminar's cleaning model has saved {usd(saved)} at {name}, "
        f"{saved / target:.0%} of the {usd(target)} business case."
    ]
    summary.append(
        f"Cleaning stayed safe: no clean ended early in {C.N_WEEKS} weeks."
        if early_n == 0
        else f"{early_n} cleaning steps ended early, all caught by our monitoring."
    )
    summary.append(CAUSE[cause].format(**vals))
    if bool(gate["passes"]):
        summary.append(
            f"Our updated model, v2.1, passed our upgrade check on your data and adds about {usd(float(gate['diff_week']))} "
            "a week; it's ready for a two-week trial on one line."
        )

    timeline: list[list[str]] = []
    if cause == "healthy":
        timeline.append(["Since go-live", f"No incidents in {C.N_WEEKS} weeks, and no clean ended early.", "Laminar monitoring"])
    else:
        timeline.append([vals["flagged"], DETECTED[cause].format(**vals), "Laminar monitoring"])
    for p in (plan or {}).get("phases", []):
        when = fdate(p["start"]) if p["start"] == p["end"] else f"{fdate(p['start'])} to {fdate(p['end'])}"
        timeline.append([when, f"{p['phase']}: {p['what']} Done when: {p['done'].lower()}.", p["owner"]])
    if not plan:
        timeline.append([f"By {fdate(renewal)}", "Renewal review: results, the v2.1 trial and where to go next.", "Account manager"])

    phases = (plan or {}).get("phases", [])
    goal_date = phases[1]["end"] if len(phases) > 1 else as_of + timedelta(days=28)
    goals = [
        f"Savings at or above the business case every week from {fdate(goal_date)}.",
        "No clean ends early, and every model change passes the shadow replay and a trial before it reaches your lines.",
    ]
    goals.append(
        f"v2.1 on every line by {fdate(goal_date + timedelta(days=28))}."
        if bool(gate["passes"])
        else "v2.1 retrained and through the upgrade check before it runs your lines."
    )
    if ex["open"] > 0:
        goals.append(
            f"Walk the {ex['open']} CIP circuits still on timers together and agree which to add first; they're worth about "
            f"{usd(round(ex['potential_year'], -3))} a year."
        )

    upgrade = [
        ["Replayed on your data", f"The last {C.REPLAY_WEEKS[1] - C.REPLAY_WEEKS[0] + 1} weeks: {int(gate['decided'])} cleaning steps"],
        ["Early calls", f"{int(gate['early_cand'])} of {int(gate['decided'])}"],
        [
            "Extra savings per week",
            f"{usd(float(gate['diff_week']))} (95% interval {usd(float(gate['diff_week_lo']))} to {usd(float(gate['diff_week_hi']))})",
        ],
        ["Trial", "Two weeks on one line, with a validation swab on each product"],
        ["Rolls back if", "Any early call, or savings below today three days running"],
    ]
    return {
        "site": site,
        "title": f"{name}, {C.SITES[site]['industry'].lower()}: renewal review",
        "subtitle": f"Prepared for the {date_y(renewal)} renewal, with results to {date_y(as_of)}. Simulated data.",
        "tone": STATUS_TONE.get(tr["status"], "healthy"),
        "summary": " ".join(summary),
        "kpis": [
            {
                "label": "Saved since go-live",
                "value": usd(saved),
                "sub": f"{usd(float(led['direct_usd']))} of it in water, chemicals and heat",
            },
            {"label": "Against the business case", "value": f"{saved / target:.0%}", "sub": f"plan: {usd(target)}"},
            {"label": "Cleans ended early", "value": str(early_n), "sub": f"of {steps_n:,} cleaning steps"},
            {"label": "Water saved", "value": f"{float(led['water_m3']):,.0f} m³", "sub": "rinse water and effluent"},
        ],
        "bridge": site_bridge(analysis, site),
        "timeline": timeline,
        "upgrade_ok": bool(gate["passes"]),
        "upgrade_verdict": str(gate["verdict"]),
        "upgrade": upgrade,
        "goals": goals,
        "expansion": ex,
        "renewal": renewal,
        "validation": [
            [v["product"], fdate(v["last"]), "Pass" if v["last_ok"] else "Fail", fdate(v["due"]), v["why"]]
            for v in validation_record(analysis, fleet, site)
        ],
    }


def build_renewal_pack(analysis: dict, fleet: Any, site: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.units import inch
    from reportlab.platypus import KeepTogether, ListFlowable, ListItem, Paragraph, Spacer, Table, TableStyle

    pc = pack_content(analysis, fleet, site)
    st = styles()
    width = WIDTH_IN * inch
    color = TONE[pc["tone"]]
    w = analysis["week"][analysis["week"]["site"] == site]
    story: list[Any] = [Paragraph(t(pc["title"]), st["title"]), Paragraph(t(pc["subtitle"]), st["sub"]), Spacer(1, 8)]
    box = Table([[Paragraph(t(pc["summary"]), st["body"])]], colWidths=[width])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F2F4F5")),
                ("LINEBEFORE", (0, 0), (0, 0), 3, colors.HexColor(color if pc["tone"] != "healthy" else "#1C2A33")),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 11),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    charts = Table(
        [
            [
                image(weekly_png(w, pc["tone"], 4.2, 2.0), 4.2, 2.0),
                image(
                    waterfall_png(
                        pc["bridge"], {pc["bridge"]["steps"][-1]["cause"]: color}, 3.1, 2.0, start="Business\ncase", end="Delivered"
                    ),
                    3.1,
                    2.0,
                ),
            ]
        ],
        colWidths=[4.25 * inch, 3.15 * inch],
    )
    charts.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story += [
        box,
        Spacer(1, 8),
        kpi_table(pc["kpis"], st, width),
        Spacer(1, 10),
        Paragraph("Savings since go-live", st["h"]),
        charts,
        Spacer(1, 8),
        Paragraph("What happened and what we're doing", st["h"]),
        data_table(["When", "What", "Who"], [[t(a), t(b), t(c)] for a, b, c in pc["timeline"]], [1.25, 4.45, 1.7], st),
        Spacer(1, 10),
    ]
    if pc["upgrade_ok"]:
        story += [
            KeepTogether(
                [
                    Paragraph("The v2.1 trial", st["h"]),
                    Paragraph(
                        t(
                            "v2.1 removes the sensor's zero before it reads a cleaning step, so drift can't fool it, and it hands any "
                            "product it hasn't seen to your timer recipe. It never runs a step longer than your timer."
                        ),
                        st["body"],
                    ),
                    Spacer(1, 5),
                    data_table(None, [[f"<b>{t(a)}</b>", t(b)] for a, b in pc["upgrade"]], [2.0, 5.4], st),
                ]
            ),
            Spacer(1, 10),
        ]
    else:
        story += [
            Paragraph("The v2.1 upgrade", st["h"]),
            Paragraph(t(f"Not ready for this site yet: {pc['upgrade_verdict']}."), st["body"]),
            Spacer(1, 10),
        ]
    story += [
        Paragraph("Goals for next quarter", st["h"]),
        ListFlowable(
            [ListItem(Paragraph(t(g), st["li"]), leftIndent=16) for g in pc["goals"]],
            bulletType="1",
            bulletFormat="%s.",
            bulletFontName=st["fonts"]["bold"],
            bulletFontSize=9,
            leftIndent=16,
            bulletColor=colors.HexColor("#1C2A33"),
        ),
        Spacer(1, 10),
    ]
    story += [
        KeepTogether(
            [
                Paragraph("Validation record", st["h"]),
                data_table(
                    ["Product", "Last swab", "Result", "Next due", "Why then"],
                    [[t(c) for c in r] for r in pc["validation"]],
                    [1.6, 1.0, 0.8, 1.0, 3.0],
                    st,
                ),
            ]
        ),
        Spacer(1, 10),
    ]
    ex = pc["expansion"]
    if ex["open"] > 0:
        story += [
            Paragraph("Where we can do more", st["h"]),
            Paragraph(
                t(
                    f"{ex['open']} of your {ex['circuits']} CIP circuits still run on fixed timers. At {C.CIRCUIT_FACTOR:.0%} of this line's "
                    f"business case, they'd save about {usd(round(ex['potential_year'], -3))} a year, about "
                    f"{usd(round(ex['cash_year'], -3))} of it in water, chemicals and heat. {ex['when']}."
                ),
                st["body"],
            ),
            Spacer(1, 10),
        ]
    story.append(
        Paragraph(
            t(
                "Savings combine direct costs (water, chemicals and heat) with line time valued at your plant's rate, and only "
                "count on cleans that were actually clean. Simulated data for a demonstration. Prepared by Laminar Technical "
                "Customer Success."
            ),
            st["note"],
        )
    )
    buf = io.BytesIO()
    document(buf, pc["title"]).build(story)
    return buf.getvalue()
