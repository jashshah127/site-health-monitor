"""Small, pure HTML building blocks and formatters. They return strings; pages decide where they go."""

from __future__ import annotations

import html as _html
from collections.abc import Iterable, Sequence

import numpy as np
import pandas as pd

from shm import config as C

from .theme import TEXT, TINT, TONE, tone


def usd(x: float) -> str:
    return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


def fdate(d) -> str:
    d = pd.Timestamp(d)
    return f"{d:%b} {d.day}"


def fdate_y(d) -> str:
    d = pd.Timestamp(d)
    return f"{d:%b} {d.day}, {d.year}"


def esc(text) -> str:
    """Escape for raw HTML. Dollar signs are entities so Streamlit doesn't read them as maths."""
    return _html.escape(str(text)).replace("$", "&#36;")


def md(text: str) -> str:
    """Streamlit markdown reads $...$ as maths."""
    return text.replace("$", "\\$")


def site_label(s: str) -> str:
    return f"{C.SITES[s]['name']} ({C.SITES[s]['industry']})"


def heading(title: str, lede: str | None = None) -> str:
    return f"<h2 class='page'>{esc(title)}</h2>" + (f"<p class='lede'>{esc(lede)}</p>" if lede else "")


def section(title: str) -> str:
    return f"<h3 class='sec'>{esc(title)}</h3>"


def pill(text: str, key: str) -> str:
    return f"<span class='pill' style='color:{TEXT[key]};background:{TINT[key]}'>{esc(text)}</span>"


def callout(text: str, key: str = "healthy") -> str:
    return f"<div class='callout' style='--tone:{TONE[key]}'>{text}</div>"


def table(
    header: Sequence[str], rows: Iterable[Sequence[str]], widths: Sequence[int], numeric: Sequence[int] = (), total: bool = False
) -> str:
    """A wrapping table. Cells are trusted HTML: escape content before passing it in. numeric: right-aligned columns."""
    rows = list(rows)
    cols = "".join(f"<col style='width:{w}%'>" for w in widths)
    head = "".join(f"<th class='{'num' if i in numeric else ''}'>{h}</th>" for i, h in enumerate(header))
    body = "".join(
        f"<tr class='{'total' if total and r == len(rows) - 1 else ''}'>"
        + "".join(f"<td class='{'num' if i in numeric else ''}'>{c}</td>" for i, c in enumerate(row))
        + "</tr>"
        for r, row in enumerate(rows)
    )
    return (
        f"<div class='scroll'><table class='t'><colgroup>{cols}</colgroup><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def readouts(cells: Sequence[tuple[str, str, str]]) -> str:
    inner = "".join(
        f"<div class='cell'><div class='label'>{esc(a)}</div><div class='value'>{esc(b)}</div><div class='sub'>{esc(c)}</div></div>"
        for a, b, c in cells
    )
    return f"<div class='readouts'>{inner}</div>"


def stat(label: str, value: str, sub: str) -> str:
    """One figure at full width, for a column that holds a single number."""
    return f"<div class='stat'><div class='label'>{esc(label)}</div><div class='value'>{esc(value)}</div><div class='sub'>{esc(sub)}</div></div>"


def status_strip(cells: Sequence[tuple[str, str, str, str | None]]) -> str:
    """(label, value, sub, tone key or None). A tone marks the cell abnormal."""
    inner = "".join(
        f"<div class='cell{' abn' if k else ''}' style='--tone:{TONE[k] if k else 'transparent'}'><div class='label'>{esc(a)}</div>"
        f"<div class='value'>{esc(b)}</div><div class='sub'>{esc(c)}</div></div>"
        for a, b, c, k in cells
    )
    return f"<div class='strip'>{inner}</div>"


def sparkline(values: Sequence[float], color: str, width: int = 220, height: int = 36, target: float = 1.0) -> str:
    """Weekly share of target as a tiny line; the dotted line is the target."""
    v = np.asarray(values, dtype=float)
    lo, hi = min(0.0, float(v.min())), max(1.2, float(v.max()))
    xs = np.linspace(2, width - 2, len(v))
    ys = height - 2 - (v - lo) / (hi - lo) * (height - 4)
    ty = height - 2 - (target - lo) / (hi - lo) * (height - 4)
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys, strict=False))
    return (
        f"<svg width='100%' height='{height}' viewBox='0 0 {width} {height}' preserveAspectRatio='none' role='img' "
        f"aria-label='Weekly savings against target'><line x1='0' x2='{width}' y1='{ty:.1f}' y2='{ty:.1f}' stroke='#B5BEC4' "
        f"stroke-dasharray='3 3' stroke-width='1'/><polyline points='{pts}' fill='none' stroke='{color}' stroke-width='1.8' "
        "vector-effect='non-scaling-stroke'/></svg>"
    )


def incident_card(t: dict) -> str:
    key = tone(t)
    found = [e for e in t["evidence"] if e["kind"] == "finding"]
    clear = [e for e in t["evidence"] if e["kind"] != "finding"]
    li = lambda items, cls: "".join(f"<li class='{cls}'>{esc(e['text'])}</li>" for e in items)
    right = f"<div><div class='subhead'>Ruled out</div><ul>{li(clear, 'r')}</ul></div>" if clear else "<div></div>"
    return (
        f"<div class='incident' style='--tone:{TONE[key]};--tone-text:{TEXT[key]}'>"
        f"<div class='cause'>{esc(t['status'])}: {esc(t['cause_label'])}</div><h3>{esc(t['headline'])}</h3>"
        f"<div class='cols'><div><div class='subhead'>Findings</div><ul>{li(found, 'f')}</ul></div>{right}</div>"
        f"<div class='next'><b>Next:</b> {esc(t['action'])}</div></div>"
    )


def site_tile(s: str, t: dict, weekly_share: Sequence[float]) -> str:
    key = tone(t)
    cfg = C.SITES[s]
    stake = f"<b>{esc(usd(t['stake_week']))}</b> a week" if t["stake_week"] else "<b>None</b>"
    return (
        f"<div class='tile' style='--tone:{TONE[key]}'><div class='name'>{esc(cfg['name'])}</div>"
        f"<div class='industry'>{esc(cfg['industry'])}</div>{pill(t['status'], key)}"
        f"<div class='big'>{t['delivered_28']:.0%}</div><div class='of'>of target, last 4 weeks</div>"
        f"{sparkline(weekly_share, TONE[key])}"
        f"<div class='row'><span>At stake</span><span>{stake}</span></div>"
        f"<div class='row'><span>Renewal</span><span><b>{esc(fdate(cfg['renewal']))}</b>, in {t['renewal_days']} days</span></div>"
        f"<div class='next'>{esc(t['next_action'])}</div></div>"
    )


def checks_list(res: dict) -> str:
    mark = lambda ok: "✓" if ok else "✗"
    return (
        f"<div class='checks'>{mark(not res['unknown'])} Every number matches the computed facts ({res['n']} numbers)<br>"
        f"{mark(not res['missing'])} Nothing from the template was dropped<br>"
        f"{mark(not res['absolutes'])} No absolute claims such as guarantee, always or never</div>"
    )


def reasons(res: dict) -> str:
    out = []
    if res.get("unknown"):
        out.append(f"used {', '.join(res['unknown'])}, which isn't in the facts")
    if res.get("missing"):
        out.append(f"dropped {', '.join(res['missing'])}")
    if res.get("absolutes"):
        out.append(f"made an absolute claim ({', '.join(res['absolutes'])})")
    return "; ".join(out) or "failed a check"
