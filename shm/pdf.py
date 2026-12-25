"""PDFs: shared building blocks (fonts, styles, tables, charts) and the one-page executive summary.

Typeset in IBM Plex Sans, the app's typeface, when the font files are present; otherwise Helvetica. Charts follow the app's rule:
color means abnormal, so a healthy site stays gray.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pandas as pd

from . import config as C
from .brief import date_y

FONT_DIR = Path(__file__).resolve().parent.parent / "static" / "fonts"
FACES = {
    "Plex": "IBMPlexSans-Regular.ttf",
    "Plex-Medium": "IBMPlexSans-Medium.ttf",
    "Plex-SemiBold": "IBMPlexSans-SemiBold.ttf",
    "PlexCond-SemiBold": "IBMPlexSansCondensed-SemiBold.ttf",
}
INK, STEEL, RULE, PANEL, QUIET = "#1C2A33", "#6A7882", "#D3D9DD", "#F2F4F5", "#9AA5AD"
TONE = {"healthy": QUIET, "sensor": "#C2412D", "inputs": "#2F6690", "plant": "#B7791F", "heating": "#B7791F", "safety": "#8F1F14"}
STATUS_TONE = {"Stop": "safety", "Action": "sensor", "Upgrade ready": "inputs", "Customer action": "plant", "Healthy": "healthy"}
WIDTH_IN = 7.4  # text width on US Letter with 0.55 in margins


def register_fonts() -> dict[str, str]:
    """Register IBM Plex Sans with ReportLab; fall back to Helvetica if the files are missing."""
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if not all((FONT_DIR / f).exists() for f in FACES.values()):
        return {"body": "Helvetica", "bold": "Helvetica-Bold", "head": "Helvetica-Bold"}
    for name, file in FACES.items():
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file)))
    for bold, italic, face in ((0, 0, "Plex"), (1, 0, "Plex-SemiBold"), (0, 1, "Plex"), (1, 1, "Plex-SemiBold")):
        addMapping("Plex", bold, italic, face)
    return {"body": "Plex", "bold": "Plex-SemiBold", "head": "PlexCond-SemiBold"}


def t(text: Any) -> str:
    """Escape for ReportLab markup and use typographic apostrophes."""
    return escape(str(text)).replace("'", "\u2019")


def styles(tight: bool = False) -> dict[str, Any]:
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle

    f = register_fonts()
    ink, steel = colors.HexColor(INK), colors.HexColor(STEEL)

    def s(name: str, font: str = f["body"], color: Any = ink, **kw: Any) -> ParagraphStyle:
        return ParagraphStyle(name, fontName=font, textColor=color, **kw)

    return {
        "fonts": f,
        "title": s("title", f["head"], fontSize=19, leading=23),
        "sub": s("sub", fontSize=9, leading=12, color=steel),
        "body": s("body", fontSize=10, leading=14.2),
        "h": s("h", f["head"], fontSize=11, leading=14, spaceAfter=5),
        "kl": s("kl", fontSize=7.8, leading=10, color=steel),
        "kv": s("kv", f["head"], fontSize=15, leading=18.5),
        "th": s("th", f["bold"], fontSize=7.8, leading=10, color=steel),
        "td": s("td", fontSize=7.9 if tight else 8.2, leading=10 if tight else 10.6),
        "li": s("li", fontSize=8.4 if tight else 8.8, leading=11 if tight else 12),
        "note": s("note", fontSize=7, leading=9.2, color=steel),
    }


def kpi_table(kpis: list[dict], st: dict, width: float) -> Any:
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    cells = [[Paragraph(t(k["label"]), st["kl"]), Paragraph(t(k["value"]), st["kv"]), Paragraph(t(k["sub"]), st["kl"])] for k in kpis]
    table = Table([cells], colWidths=[width / len(kpis)] * len(kpis))
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PANEL)),
                ("LINEAFTER", (0, 0), (-2, 0), 5, colors.white),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    return table


def data_table(
    header: list[str] | None, rows: list[list[str]], widths_in: list[float], st: dict, shade_col: list[str] | None = None
) -> Any:
    """Rows are trusted ReportLab markup (escape with t()). shade_col tints the second column per row, for status cells."""
    from reportlab.lib import colors
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, Table, TableStyle

    head = [[Paragraph(t(h), st["th"]) for h in header]] if header else []
    body = head + [[Paragraph(c, st["td"]) for c in r] for r in rows]
    table = Table(body, colWidths=[w * inch for w in widths_in], repeatRows=1 if header else 0)
    ts = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8 if header else 0.4, colors.HexColor(RULE if header else "#E6EAEC")),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#E6EAEC")),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]
    ts += [("BACKGROUND", (1, i), (1, i), colors.HexColor(c)) for i, c in enumerate(shade_col or [], start=1 if header else 0)]
    table.setStyle(TableStyle(ts))
    return table


def document(buf: io.BytesIO, title: str) -> Any:
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate

    return SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.55 * inch,
        rightMargin=0.55 * inch,
        topMargin=0.45 * inch,
        bottomMargin=0.4 * inch,
        title=title,
        author="Site Health Monitor",
    )


def image(png: bytes, width_in: float, height_in: float) -> Any:
    from reportlab.lib.units import inch
    from reportlab.platypus import Image

    return Image(io.BytesIO(png), width=width_in * inch, height=height_in * inch)


# ---------------------------------------------------------------- charts (Matplotlib)


def _plt() -> Any:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    if (FONT_DIR / FACES["Plex"]).exists():
        font_manager.fontManager.addfont(str(FONT_DIR / FACES["Plex"]))
        plt.rcParams["font.family"] = "IBM Plex Sans"
    return plt


def _axes(ax: Any) -> None:
    ax.tick_params(labelsize=7, colors=STEEL, length=2)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#C9D1D6")
    ax.grid(axis="y", color="#E3E7EA", lw=0.7)
    ax.set_axisbelow(True)


def _png(fig: Any) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=220)
    _plt().close(fig)
    return buf.getvalue()


def trend_png(weekly: pd.DataFrame, colors: dict[str, str], width: float, height: float) -> bytes:
    """Weekly share of target per site, labeled at the line ends instead of a legend."""
    import matplotlib.dates as mdates

    plt = _plt()
    fig, ax = plt.subplots(figsize=(width, height), dpi=220)
    for s in sorted(C.SITES, key=lambda s: colors[s] != QUIET):
        w = weekly[weekly["site"] == s]
        quiet = colors[s] == QUIET
        ax.plot(w["week_start"], 100 * w["delivered"], color=colors[s], lw=1.1 if quiet else 1.8, marker="o", ms=1.6 if quiet else 2.2)
        ax.annotate(
            C.SITES[s]["name"].replace("Site ", ""),
            (w["week_start"].iloc[-1], 100 * w["delivered"].iloc[-1]),
            xytext=(4, 0),
            textcoords="offset points",
            fontsize=7,
            color=colors[s],
            va="center",
        )
    ax.axhline(100, color=STEEL, lw=0.8, ls=(0, (2, 2)))
    ax.set_ylim(0, 125)
    ax.set_ylabel("% of target", fontsize=7, color=STEEL)
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    _axes(ax)
    ax.set_title("Savings against target, by week", fontsize=8.5, color=INK, loc="left")
    fig.tight_layout(pad=0.3)
    return _png(fig)


def waterfall_png(
    bridge: dict, colors: dict[str, str], width: float, height: float, start: str = "Target", end: str = "Delivered"
) -> bytes:
    """A savings bridge. colors maps each step's cause to a color; totals are ink, gains stay gray."""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(width, height), dpi=220)
    labels, bottoms, heights, fills, levels = [start], [0.0], [float(bridge["target"])], [INK], [float(bridge["target"])]
    run = float(bridge["target"])
    for step in bridge["steps"]:
        v = float(step["value"])
        labels.append(step.get("short", step["label"]))
        bottoms.append(run if v >= 0 else run + v)
        heights.append(abs(v))
        fills.append(colors.get(step["cause"], QUIET) if v < 0 else QUIET)
        run += v
        levels.append(run)
    labels.append(end)
    bottoms.append(0.0)
    heights.append(float(bridge["actual"]))
    fills.append(INK)
    xs = list(range(len(labels)))
    ax.bar(xs, heights, bottom=bottoms, color=fills, width=0.62)
    for i, level in enumerate(levels):
        ax.plot([i + 0.31, i + 0.69], [level, level], color="#B5BEC4", lw=0.6)
    values = [bridge["target"], *[s["value"] for s in bridge["steps"]], bridge["actual"]]
    for x, b, h, v in zip(xs, bottoms, heights, values, strict=True):
        txt = f"${v:,.0f}" if x in (0, len(labels) - 1) else (f"+${v:,.0f}" if v >= 0 else f"-${abs(v):,.0f}")
        ax.text(x, b + h, txt, ha="center", va="bottom", fontsize=6.6, color=INK)
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=6.4, color=STEEL)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"${v / 1000:,.0f}k"))
    ax.set_ylim(0, max(bridge["target"], bridge["actual"]) * 1.15)
    _axes(ax)
    fig.tight_layout(pad=0.3)
    return _png(fig)


def weekly_png(w: pd.DataFrame, tone: str, width: float, height: float) -> bytes:
    """One site's weekly savings against its business case; weeks under 90% take the site's color."""
    import matplotlib.dates as mdates

    plt = _plt()
    fig, ax = plt.subplots(figsize=(width, height), dpi=220)
    fills = [TONE[tone] if (tone != "healthy" and d < 0.9) else QUIET for d in w["delivered"]]
    ax.bar(w["week_start"], w["usd"], width=5, color=fills)
    ax.plot(w["week_start"], w["case_usd"], color=INK, lw=1, ls=(0, (2, 2)))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    _axes(ax)
    ax.set_title("Weekly savings; the dotted line is the business case", fontsize=8.5, color=INK, loc="left")
    fig.tight_layout(pad=0.3)
    return _png(fig)


# ---------------------------------------------------------------- executive summary


def build_pdf(brief: dict, weekly: pd.DataFrame, summary: str | None = None) -> bytes:
    """The exec summary on one page of US Letter."""
    from reportlab.lib import colors
    from reportlab.lib.units import inch
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, Spacer, Table, TableStyle

    text = summary or brief["summary"]
    tight = len(brief["decisions"]) > 3 or len(text) > 520
    st = styles(tight)
    width = WIDTH_IN * inch
    as_of = brief["as_of"]
    story: list[Any] = [
        Paragraph("Site Health: executive summary", st["title"]),
        Paragraph(f"Week ending {date_y(as_of)}. Four clean-in-place sites, simulated data.", st["sub"]),
        Spacer(1, 8),
    ]
    box = Table([[Paragraph(t(text), st["body"])]], colWidths=[width])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PANEL)),
                ("LINEBEFORE", (0, 0), (0, 0), 3, colors.HexColor(INK)),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 11),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story += [box, Spacer(1, 8), kpi_table(brief["kpis"], st, width), Spacer(1, 9), Paragraph("Sites", st["h"])]
    rows = [
        [
            f"<b>{t(x['name'])}</b><br/>{t(x['industry'])}",
            f"<font color='{x['ink']}'><b>{t(x['status'])}</b></font>",
            t(x["going"]),
            t(x["doing"]),
            f"<b>{t(x['worth'])}</b>",
            f"{t(date_y(x['renewal_date']))}<br/>{x['renewal_days']} days",
        ]
        for x in brief["sites"]
    ]
    story += [
        data_table(
            ["Site", "Status", "What's going on", "What we're doing", "Worth per week", "Renewal"],
            rows,
            [0.85, 0.8, 2.75, 1.55, 0.62, 0.83],
            st,
            [x["tint"] for x in brief["sites"]],
        ),
        Spacer(1, 9),
    ]
    chart_h = 1.3 if tight else 1.72
    line = {x["site"]: x["line"] for x in brief["sites"]}
    tones = {x["cause"]: x["line"] for x in brief["sites"]}
    charts = Table(
        [
            [
                image(waterfall_png(brief["bridge"], tones, 3.95, chart_h, start="Target", end="Delivered"), 3.95, chart_h),
                image(trend_png(weekly, line, 3.35, chart_h), 3.35, chart_h),
            ]
        ],
        colWidths=[4.0 * inch, 3.4 * inch],
    )
    charts.setStyle(
        TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")])
    )
    story += [
        Paragraph(f"Where the money went, last {brief['bridge']['weeks']} weeks", st["h"]),
        charts,
        Spacer(1, 6),
        Paragraph("Decisions needed", st["h"]),
        ListFlowable(
            [ListItem(Paragraph(t(d), st["li"]), leftIndent=16) for d in brief["decisions"]],
            bulletType="1",
            bulletFormat="%s.",
            bulletFontName=st["fonts"]["bold"],
            bulletFontSize=9,
            leftIndent=16,
            bulletColor=colors.HexColor(INK),
        ),
    ]
    c = brief["costs"]
    story += [
        Spacer(1, 8),
        Paragraph(
            t(
                "Target is each site's business case, set at go-live. Savings combine direct costs (water, chemicals and heat) with line time "
                f"valued at the plant's rate. Costs: line time ${c['line_usd_per_min']:,.2f} a minute, water and effluent "
                f"${c['water_usd_per_m3']:,.2f} per cubic metre, caustic and heat ${c['caustic_usd_per_min']:,.2f} a minute. "
                "All data is simulated; no Laminar data is used. Built by Jash Shah."
            ),
            st["note"],
        ),
    ]
    buf = io.BytesIO()
    document(buf, f"Site Health executive summary, week ending {date_y(as_of)}").build(story)
    return buf.getvalue()
