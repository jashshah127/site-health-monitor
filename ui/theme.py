"""Design tokens, page CSS and the Plotly template.

One rule runs through the whole interface, borrowed from high-performance control-room screens
(ISA-101): color means abnormal. Healthy sites and normal signals stay steel gray; only a problem gets
color, so the eye goes straight to what needs action.
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

INK = "#1C2A33"  # enamel on steel: text, primary actions
STEEL = "#6A7882"  # secondary text, normal-state lines
QUIET = "#9AA5AD"  # healthy series in charts
RULE = "#D3D9DD"  # hairlines
GRID = "#DDE2E5"
CANVAS = "#F2F4F5"  # stainless: the page
PANEL = "#FFFFFF"

ALARM = "#C2412D"  # a fault we must fix
STOP = "#8F1F14"  # cleaning safety: stop
ADVISORY = "#B7791F"  # the customer's equipment
INFO = "#2F6690"  # an upgrade is ready

TONE = {"safety": STOP, "sensor": ALARM, "inputs": INFO, "plant": ADVISORY, "heating": ADVISORY, "healthy": QUIET}
TINT = {"safety": "#F3DCD8", "sensor": "#F7E3DF", "inputs": "#E2EBF3", "plant": "#F5EBDA", "heating": "#F5EBDA", "healthy": "#E9EDEF"}
TEXT = {"safety": "#7E1B11", "sensor": "#A3361F", "inputs": "#285A80", "plant": "#8A5A12", "heating": "#8A5A12", "healthy": "#55626B"}
STATUS_TONE = {"Stop": "safety", "Action": "sensor", "Upgrade ready": "inputs", "Customer action": "plant", "Healthy": "healthy"}

FONT = "'IBM Plex Sans', 'Helvetica Neue', Arial, sans-serif"
FONT_NARROW = "'IBM Plex Sans Condensed', 'Arial Narrow', Arial, sans-serif"


def tone(t: dict) -> str:
    """A site's tone from its triage status (an upgrade that can't ship reads as a fault to fix)."""
    return STATUS_TONE.get(t["status"], "healthy")


CSS = f"""<style>
:root {{ --ink: {INK}; --steel: {STEEL}; --rule: {RULE}; --canvas: {CANVAS}; --panel: {PANEL}; --info: {INFO}; }}
[data-testid="stHeader"] {{ background: var(--panel); border-bottom: 1px solid var(--rule); }}
.block-container {{ max-width: 1220px; padding-top: 4.6rem; padding-bottom: 4rem; }}
/* Streamlit's wide layout pads the page by 5rem a side. At a laptop screen share (1440px at 125% zoom) that left a 692px
   column, so tables scrolled sideways. Padding now scales with the window. */
.block-container, [data-testid="stMainBlockContainer"] {{ padding-left: clamp(1.25rem, 3.2vw, 3rem) !important;
    padding-right: clamp(1.25rem, 3.2vw, 3rem) !important; }}
h2.page, h3.sec, .incident h3, .card h4 {{ font-family: {FONT_NARROW} !important; color: var(--ink); letter-spacing: -0.005em; }}
h2.page {{ font-size: 1.9rem; font-weight: 600; margin: 0.2rem 0 0.15rem; padding: 0; }}
h3.sec {{ font-size: 1.3rem; font-weight: 600; margin: 1.6rem 0 0.4rem; padding: 0; }}
p.lede {{ color: #3D4B54; font-size: 1.02rem; max-width: 46rem; margin: 0 0 1rem; line-height: 1.5; }}
.num, td.num {{ font-variant-numeric: tabular-nums; }}
.strip {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); background: var(--panel); border: 1px solid var(--rule);
          border-radius: 2px; margin: 0 0 1.5rem; }}
.strip .cell {{ padding: 0.65rem 1rem 0.7rem; border-left: 1px solid var(--rule); }}
.strip .cell:first-child {{ border-left: 0; }}
.strip .cell.abn {{ box-shadow: inset 3px 0 0 var(--tone); }}
.strip .label {{ color: var(--steel); font-size: 0.82rem; }}
.strip .value {{ font-family: {FONT_NARROW}; font-size: 1.5rem; font-weight: 600; line-height: 1.2; font-variant-numeric: tabular-nums; }}
.strip .sub {{ color: var(--steel); font-size: 0.82rem; }}
.tour {{ display: flex; gap: 0.8rem; align-items: baseline; flex-wrap: wrap; background: var(--panel); border: 1px solid var(--rule);
          border-left: 4px solid var(--ink); padding: 0.6rem 1rem; margin: 0 0 1.1rem; }}
.tour .count {{ color: var(--steel); font-size: 0.86rem; font-variant-numeric: tabular-nums; }}
.tour .title {{ font-family: {FONT_NARROW}; font-weight: 600; font-size: 1.15rem; }}
.tour .line {{ color: #3D4B54; }}
.sandbox {{ border: 1.5px dashed {INFO}; background: #F3F7FA; color: #20425C; padding: 0.7rem 1rem; border-radius: 2px; margin: 0 0 1.1rem; }}
.callout {{ background: var(--panel); border: 1px solid var(--rule); box-shadow: inset 3px 0 0 var(--tone); padding: 0.75rem 1rem;
            margin: 0.6rem 0 0.9rem; line-height: 1.5; max-width: 62rem; }}
.scroll {{ overflow-x: auto; margin: 0.4rem 0 1.4rem; }}
table.t {{ border-collapse: collapse; width: 100%; table-layout: fixed; background: var(--panel); border: 1px solid var(--rule);
           font-size: 0.93rem; table-layout: fixed; }}
table.t th {{ text-align: left; font-weight: 600; color: var(--steel); background: #F7F8F9; border-bottom: 1px solid var(--rule);
              padding: 0.55rem 0.7rem; vertical-align: bottom; }}
table.t td {{ vertical-align: top; border-bottom: 1px solid #E6EAEC; padding: 0.6rem 0.7rem; line-height: 1.45; overflow-wrap: anywhere; }}
table.t tr:last-child td {{ border-bottom: 0; }}
table.t td.num, table.t th.num {{ text-align: right; }}
table.t td.num {{ overflow-wrap: normal; }}
table.t .pill {{ white-space: normal; max-width: 100%; }}
table.t tr.total td {{ font-weight: 600; background: #F7F8F9; }}
.pill {{ display: inline-block; padding: 0.08rem 0.5rem; border-radius: 2px; font-weight: 600; font-size: 0.86rem; white-space: nowrap; }}
.muted {{ color: var(--steel); }}
.incident {{ background: var(--panel); border: 1px solid var(--rule); border-top: 3px solid var(--tone); padding: 1.05rem 1.3rem 1rem;
             margin: 0.5rem 0 1.2rem; }}
.incident .cause {{ color: var(--tone-text); font-weight: 600; font-size: 0.92rem; }}
.incident h3 {{ font-size: 1.5rem; font-weight: 600; margin: 0.2rem 0 0.9rem; max-width: 50rem; line-height: 1.28; padding: 0; }}
.incident .cols {{ display: grid; grid-template-columns: 1.25fr 1fr; gap: 1.6rem; }}
.incident .subhead {{ color: var(--steel); font-size: 0.86rem; margin-bottom: 0.35rem; }}
.incident ul {{ list-style: none; margin: 0; padding: 0; }}
.incident li {{ padding-left: 1.25rem; position: relative; margin: 0 0 0.45rem; line-height: 1.45; }}
.incident li.f::before {{ content: ""; position: absolute; left: 0.15rem; top: 0.48rem; width: 0.5rem; height: 0.5rem; background: var(--tone); }}
.incident li.r {{ color: #46545D; }}
.incident li.r::before {{ content: "✓"; position: absolute; left: 0.05rem; top: 0; color: var(--steel); }}
.incident .next {{ margin-top: 0.85rem; padding-top: 0.75rem; border-top: 1px solid var(--rule); max-width: 62rem; line-height: 1.5; }}
.readouts {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0; border: 1px solid var(--rule); background: var(--panel);
             margin: 0 0 1.3rem; }}
.readouts .cell {{ padding: 0.6rem 0.9rem; border-left: 1px solid var(--rule); }}
.readouts .cell:first-child {{ border-left: 0; }}
.readouts .label {{ color: var(--steel); font-size: 0.82rem; }}
.readouts .value {{ font-family: {FONT_NARROW}; font-size: 1.35rem; font-weight: 600; font-variant-numeric: tabular-nums; }}
.readouts .sub {{ color: var(--steel); font-size: 0.82rem; }}
.ask {{ background: var(--panel); border: 1px solid var(--rule); padding: 0.85rem 1.15rem 0.6rem; margin: 0.2rem 0 1.2rem; max-width: 62rem; }}
.ask .subhead {{ color: var(--steel); font-size: 0.86rem; margin-bottom: 0.3rem; }}
.ask ol {{ margin: 0 0 0.3rem; padding-left: 1.25rem; }}
.ask li {{ margin-bottom: 0.35rem; line-height: 1.45; }}
code.tag {{ font-size: 0.84rem; color: var(--ink); background: #F2F4F5; padding: 0.05rem 0.3rem; border-radius: 2px; overflow-wrap: normal; word-break: normal; }}
.stat {{ background: var(--panel); border: 1px solid var(--rule); padding: 0.7rem 0.95rem; margin: 2.6rem 0 0.8rem; }}
.stat .label {{ color: var(--steel); font-size: 0.82rem; }}
.stat .value {{ font-family: {FONT_NARROW}; font-size: 2rem; font-weight: 600; line-height: 1.15; font-variant-numeric: tabular-nums; }}
.stat .sub {{ color: var(--steel); font-size: 0.86rem; }}
.tile {{ background: var(--panel); border: 1px solid var(--rule); border-top: 3px solid var(--tone); padding: 0.85rem 1rem 0.9rem; }}
.tile .name {{ font-family: {FONT_NARROW}; font-size: 1.3rem; font-weight: 600; line-height: 1.15; }}
.tile .industry {{ color: var(--steel); font-size: 0.88rem; margin-bottom: 0.55rem; }}
.tile .big {{ font-family: {FONT_NARROW}; font-size: 2.4rem; font-weight: 600; line-height: 1; margin-top: 0.75rem; font-variant-numeric: tabular-nums; }}
.tile .of {{ color: var(--steel); font-size: 0.84rem; margin: 0.15rem 0 0.35rem; }}
.tile .row {{ display: flex; justify-content: space-between; gap: 0.5rem; color: var(--steel); font-size: 0.86rem; margin-top: 0.35rem; }}
.tile .row b {{ color: var(--ink); font-weight: 600; font-variant-numeric: tabular-nums; }}
.tile .next {{ margin-top: 0.65rem; padding-top: 0.55rem; border-top: 1px solid #E6EAEC; font-size: 0.9rem; line-height: 1.35; min-height: 3.7em; }}
.brief {{ background: var(--panel); border: 1px solid var(--rule); border-left: 4px solid var(--ink); padding: 1.05rem 1.35rem;
          font-size: 1.2rem; line-height: 1.55; max-width: 62rem; margin: 0.2rem 0 0.8rem; }}
.note {{ background: var(--panel); border: 1px solid var(--rule); padding: 1.1rem 1.3rem; line-height: 1.6; max-width: 44rem; }}
.note p {{ margin: 0 0 0.85rem; }}
.note p:last-child {{ margin-bottom: 0; }}
.checks {{ margin: 0.5rem 0 0; color: #2B3A44; font-size: 0.93rem; line-height: 1.75; }}
.card {{ background: var(--panel); border: 1px solid var(--rule); padding: 0.9rem 1.1rem; min-height: 15.5rem; line-height: 1.5; }}
.card h4 {{ font-size: 1.12rem; margin: 0 0 0.4rem; padding: 0; }}
.card ul {{ margin: 0; padding-left: 1.1rem; }}
button:focus-visible, a:focus-visible, [role="tab"]:focus-visible {{ outline: 2px solid var(--info) !important; outline-offset: 2px; }}
@media (max-width: 760px) {{
  .strip, .readouts {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .strip .cell:nth-child(3), .readouts .cell:nth-child(3) {{ border-left: 0; }}
  .incident .cols {{ grid-template-columns: 1fr; }}
  .card {{ min-height: 0; }}
}}
@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}
</style>"""


def _template() -> go.layout.Template:
    axis = {
        "showgrid": False,
        "linecolor": RULE,
        "ticks": "outside",
        "tickcolor": RULE,
        "zeroline": False,
        "tickfont": {"color": STEEL},
        "title": {"font": {"color": STEEL, "size": 12}},
    }
    return go.layout.Template(
        layout={
            "font": {"family": FONT, "size": 13, "color": INK},
            "title": {"font": {"family": FONT_NARROW, "size": 16, "color": INK}, "x": 0, "xanchor": "left"},
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
            "colorway": [QUIET, INFO, ADVISORY, ALARM, STEEL],
            "xaxis": axis,
            "yaxis": {**axis, "showgrid": True, "gridcolor": GRID},
            "legend": {"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom", "title": None, "font": {"color": "#3D4B54"}},
            "hoverlabel": {"bgcolor": PANEL, "bordercolor": RULE, "font": {"color": INK, "family": FONT}},
            "margin": {"l": 8, "r": 8, "t": 52, "b": 8},
        }
    )


pio.templates["shm"] = _template()
