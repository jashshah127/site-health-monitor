"""Build a static copy of the Site Health Monitor for GitHub Pages.

Every page is rendered by the app's own page code, so the numbers, tables, charts and the Plant view are identical to
the live app. A static host can't run Python, so the three things that need a server are precomputed instead: the
fault test (every site, every fault, six start days), the guided tour (one page per step) and the upgrade gate's
candidate switch. Cost assumptions stay at their defaults, and the AI rewrite is off.

Usage, from the repo root:  python tools/build_site.py docs
"""

from __future__ import annotations

import functools
import html
import json
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import markdown as md_lib
import plotly
import plotly.io as pio

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs").resolve()
REPO = "https://github.com/jashshah127/site-health-monitor"


# ---------------------------------------------------------------- a stand-in for Streamlit that writes HTML
class Block:
    def __init__(self) -> None:
        self.items: list[Any] = []

    def html(self) -> str:
        return "".join(i if isinstance(i, str) else i.html() for i in self.items)

    def __enter__(self) -> Block:
        STACK.append(self)
        return self

    def __exit__(self, *_: Any) -> None:
        STACK.pop()

    def __getattr__(self, name: str) -> Any:  # col.button(...), col.markdown(...): draw into this block
        fn = getattr(sys.modules["streamlit"], name)

        def inside(*a: Any, **k: Any) -> Any:
            STACK.append(self)
            try:
                return fn(*a, **k)
            finally:
                STACK.pop()

        return inside


class Row:
    def __init__(self, spec: Any, gap: str = "medium") -> None:
        widths = [1] * spec if isinstance(spec, int) else list(spec)
        self.widths, self.cols, self.gap = (
            widths,
            [Block() for _ in widths],
            {"small": "0.75rem", "medium": "1.25rem", "large": "2rem"}.get(gap, "1.25rem"),
        )

    def html(self) -> str:
        grid = " ".join(f"minmax(0,{w}fr)" for w in self.widths)
        return (
            f"<div class='row' style='grid-template-columns:{grid};gap:{self.gap}'>"
            + "".join(f"<div class='col'>{c.html()}</div>" for c in self.cols)
            + "</div>"
        )


class Expander(Block):
    def __init__(self, label: str, expanded: bool = False) -> None:
        super().__init__()
        self.label, self.expanded = label, expanded

    def html(self) -> str:
        return f"<details class='exp'{' open' if self.expanded else ''}><summary>{html.escape(self.label)}</summary><div class='exp-body'>{super().html()}</div></details>"


STACK: list[Block] = [Block()]
CURRENT: dict[str, Any] = {}
FILES: dict[str, bytes] = {}


def emit(s: str) -> None:
    STACK[-1].items.append(s)


def _md(text: str, inline: bool = False) -> str:
    out = md_lib.markdown(str(text), extensions=["tables"])
    return re.sub(r"^<p>(.*)</p>$", r"\1", out, flags=re.S) if inline else out


class SessionState(dict):
    def __getattr__(self, k: str) -> Any:
        try:
            return self[k]
        except KeyError as e:
            raise AttributeError(k) from e

    def __setattr__(self, k: str, v: Any) -> None:
        self[k] = v


MEMO: dict[Any, Any] = {}


def _cache(*dargs: Any, **_: Any) -> Any:
    def wrap(fn: Any) -> Any:
        @functools.wraps(fn)
        def inner(*a: Any, **k: Any) -> Any:
            try:
                key = (fn.__module__, fn.__qualname__, a, tuple(sorted(k.items())))
                hash(key)
            except TypeError:
                return fn(*a, **k)
            if key not in MEMO:
                MEMO[key] = fn(*a, **k)
            return MEMO[key]

        inner.clear = MEMO.clear  # type: ignore[attr-defined]
        return inner

    return wrap(dargs[0]) if dargs and callable(dargs[0]) else wrap


class _Quiet:
    def __getattr__(self, _: str) -> Any:
        return lambda *a, **k: None

    def __enter__(self) -> _Quiet:
        return self

    def __exit__(self, *_: Any) -> None:
        return None


def markdown(body: str, unsafe_allow_html: bool = False, **_: Any) -> None:
    text = str(body)
    emit(text if unsafe_allow_html and text.lstrip().startswith("<") else _md(text))


def caption(body: str, **_: Any) -> None:
    emit(f"<div class='caption'>{_md(body, inline=True)}</div>")


def plotly_chart(fig: Any, **_: Any) -> None:
    div = pio.to_html(
        fig, include_plotlyjs=False, full_html=False, config={"displayModeBar": False, "responsive": True}, default_width="100%"
    )
    emit(f"<div class='chart'>{div}</div>")


def graphviz_chart(dot: str, **_: Any) -> None:
    try:
        svg = subprocess.run(["dot", "-Tsvg"], input=dot.encode(), capture_output=True, check=True).stdout.decode()
        emit("<div class='graph'>" + svg[svg.index("<svg") :] + "</div>")
    except (OSError, subprocess.CalledProcessError, ValueError):
        emit("<div class='caption'>Diagram needs Graphviz to build.</div>")


def iframe(src: str, height: int = 600, **_: Any) -> None:
    if src.lstrip().lower().startswith(("<!doctype", "<html")):
        name = f"scene-{CURRENT.get('file', 'page').removesuffix('.html')}.html"
        FILES[name] = src.encode()
        src = name
    emit(f"<iframe class='scene' src='{src}' height='{height}' title='Plant view' loading='eager'></iframe>")


def button(label: str, *_: Any, **__: Any) -> bool:
    m = re.match(r"Open (Site [A-D])$", label)
    href = (
        f"site-{m.group(1)[-1].lower()}.html"
        if m
        else f"handover-{CURRENT['site'].lower()}.html"
        if label == "Open the site handover"
        else None
    )
    if href:
        emit(f"<a class='btn' href='{href}'>{html.escape(label)}</a>")
    return False


def download_button(label: str, data: Any = None, file_name: str = "file", **_: Any) -> bool:
    if data is not None:
        FILES[f"files/{file_name}"] = data if isinstance(data, bytes) else str(data).encode()
        emit(f"<a class='btn primary' href='files/{html.escape(file_name)}' download>{html.escape(label)}</a>")
    return False


def selectbox(label: str, options: Any, index: int = 0, format_func: Any = str, **_: Any) -> Any:
    opts = list(options)
    chosen = opts[index] if opts else None
    emit(
        f"<label class='sel'><span>{html.escape(label)}</span><select disabled><option>{html.escape(str(format_func(chosen)))}</option></select></label>"
    )
    return chosen


def segmented_control(label: str, options: Any, default: Any = None, format_func: Any = str, key: str = "", **_: Any) -> Any:
    opts = list(options)
    CURRENT["seen_options"] = opts
    chosen = CURRENT.get("segment") or default or fake.session_state.get(key) or (opts[0] if opts else None)
    links = CURRENT.get("segment_links", {})
    pills = "".join(
        f"<a class='seg-btn{' on' if o == chosen else ''}' href='{links.get(o, '#')}'>{html.escape(str(format_func(o)))}</a>" for o in opts
    )
    emit(f"<div class='seg'><span class='seg-label'>{html.escape(label)}</span>{pills}</div>")
    return chosen


def columns(spec: Any, gap: str = "medium", **_: Any) -> list[Block]:
    row = Row(spec, gap)
    emit(row)  # type: ignore[arg-type]
    return row.cols


def expander(label: str, expanded: bool = False, **_: Any) -> Expander:
    e = Expander(label, expanded)
    emit(e)  # type: ignore[arg-type]
    return e


def _notice(kind: str) -> Any:
    return lambda body, **_: emit(f"<div class='notice {kind}'>{_md(body, inline=True)}</div>")


fake = types.ModuleType("streamlit")
for name, fn in {
    "markdown": markdown,
    "caption": caption,
    "plotly_chart": plotly_chart,
    "graphviz_chart": graphviz_chart,
    "iframe": iframe,
    "button": button,
    "download_button": download_button,
    "selectbox": selectbox,
    "segmented_control": segmented_control,
    "columns": columns,
    "expander": expander,
    "divider": lambda *a, **k: emit("<hr>"),
    "text": lambda t, **k: emit(f"<pre>{html.escape(str(t))}</pre>"),
    "info": _notice("info"),
    "warning": _notice("warn"),
    "error": _notice("warn"),
    "success": _notice("info"),
    "cache_data": _cache,
    "cache_resource": _cache,
    "empty": lambda: _Quiet(),
    "spinner": lambda *a, **k: _Quiet(),
    "switch_page": lambda *a, **k: None,
    "rerun": lambda *a, **k: None,
    "set_page_config": lambda *a, **k: None,
    "number_input": lambda label, mn=0, mx=0, value=0, *a, **k: value,
    "form": lambda *a, **k: _Quiet(),
    "form_submit_button": lambda *a, **k: False,
}.items():
    setattr(fake, name, fn)
fake.session_state = SessionState()
fake.sidebar = _Quiet()
sys.modules["streamlit"] = fake

# ---------------------------------------------------------------- the app's own code, run against the stand-in
from shm import config as C  # noqa: E402
from shm.brief import build_brief  # noqa: E402
from shm.cli import EXPECTED  # noqa: E402
from shm.renewal_pack import build_renewal_pack  # noqa: E402
from shm.simulate import day_to_date  # noqa: E402
from ui import state, theme  # noqa: E402
from ui.components import esc, fdate, site_label, status_strip, usd  # noqa: E402
from ui.pages import exec_summary, fleet, gate, handover, intake, method, migration, note, plant, site  # noqa: E402
from ui.tour import STEPS  # noqa: E402

COSTS = (C.COSTS["line_usd_per_min"], C.COSTS["water_usd_per_m3"], C.COSTS["caustic_usd_per_min"])


def make_ctx(s: str, scenario: Any = None) -> Any:
    analysis = state.analysis_for(COSTS, scenario)
    brief = build_brief(analysis)
    key = f"exec_{COSTS}_{scenario}"
    text, source, _ = state.resolve_draft({}, brief["summary"], brief["facts"], "", "summary")
    return state.Ctx(
        state.fleet_for(scenario), analysis, brief, s, scenario, COSTS, "", key, text, source, state.exec_pdf(COSTS, scenario, text)
    )


def strip(ctx: Any) -> str:
    tri, day = ctx.tri, ctx.day
    last28 = day[day["day"] > C.AS_OF_DAY - 28]
    early = int(last28["early"].sum())
    share = float(last28["usd"].sum()) / (4 * sum(ctx.analysis["case"].values()))
    stake = sum(t["stake_week"] for t in tri.values())
    issues = [s for s, t in tri.items() if t["cause"] != "healthy"]
    risk = min(issues, key=lambda s: tri[s]["renewal_days"]) if issues else None
    return status_strip(
        [
            (
                "Cleaning safety",
                "No early calls" if early == 0 else f"{early} early calls",
                "last 4 weeks, all sites",
                "safety" if early else None,
            ),
            ("Business case delivered", f"{share:.0%}", "last 4 weeks, simulated", "plant" if share < 0.9 else None),
            ("Savings at stake", f"{usd(stake)} a week", f"{len(issues)} of {len(tri)} sites need action", "plant" if stake > 0 else None),
            (
                "Next renewal at risk",
                f"{C.SITES[risk]['name']}, {tri[risk]['renewal_days']} days" if risk else "None",
                f"renews {fdate(C.SITES[risk]['renewal'])}" if risk else "all sites on track",
                "sensor" if risk and tri[risk]["renewal_days"] < 60 else None,
            ),
        ]
    )


PAGES = [  # key, module, nav label, file (per-site pages take the site letter)
    ("plant", plant, "Plant view", "index.html"),
    ("exec", exec_summary, "Exec summary", "exec-summary.html"),
    ("fleet", fleet, "Fleet", "fleet.html"),
    ("site", site, "Site", "site-{s}.html"),
    ("handover", handover, "Handover", "handover-{s}.html"),
    ("intake", intake, "Data intake", "data-intake.html"),
    ("gate", gate, "Upgrade gate", "upgrade-gate.html"),
    ("migration", migration, "Migration", "migration.html"),
    ("note", note, "Customer note", "customer-note-{s}.html"),
    ("method", method, "How it works", "how-it-works.html"),
]
PER_SITE = {"site", "handover", "note"}


def file_for(key: str, s: str) -> str:
    return next(f for k, _, _, f in PAGES if k == key).format(s=s.lower())


def shell(title: str, body: str, active: str, s: str, ctx: Any) -> str:
    nav = "".join(f"<a href='{file_for(k, s)}'{' aria-current=page' if k == active else ''}>{label}</a>" for k, _, label, _ in PAGES)
    switch = "".join(
        f"<a class='site-link{' on' if x == s else ''}' href='{file_for(active if active in PER_SITE else 'site', x)}'>{html.escape(site_label(x))}</a>"
        for x in C.SITES
    )
    packs = "".join(
        f"<a href='files/renewal-pack-site-{x.lower()}.pdf' download>Renewal pack, {html.escape(C.SITES[x]['name'])}</a>" for x in C.SITES
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} | Site Health Monitor</title>
<meta name="description" content="Keeps deployed clean-in-place models safe and delivering after go-live. Simulated data. Built by Jash Shah.">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='4' fill='%231C2A33'/%3E%3Cpath d='M8 21l5-6 4 4 7-9' stroke='%23fff' stroke-width='2.6' fill='none'/%3E%3C/svg%3E">
<link rel="stylesheet" href="assets/site.css">{theme.CSS}
<script src="assets/plotly.min.js"></script></head>
<body><aside class="side">
<details class="menu" open><summary>Site Health Monitor</summary>
<a class="btn wide" href="tour-1.html">Start the guided tour</a>
<div class="side-h">Site</div><div class="sites">{switch}</div>
<div class="side-h">Test a fault</div><a class="btn wide" href="fault-test.html">Pick a site and a fault</a>
<div class="side-h">Downloads</div><div class="dl"><a href="files/exec-summary.pdf" download>Exec summary PDF</a>{packs}</div>
<div class="side-h">Cost assumptions</div><p class="small">Line time ${COSTS[0]:.2f} a minute, water and effluent ${COSTS[1]:.2f} per m³, caustic and heat ${COSTS[2]:.2f} a minute.</p>
<p class="small">All plant data here is simulated from washout physics. No Laminar data, customers or internals are used. Built by Jash Shah.</p>
<p class="small">This is a static copy. The live app recomputes everything when you change costs or inject a fault: <a href="{REPO}">source and run steps on GitHub</a>.</p>
</details></aside>
<div class="main"><nav class="top" aria-label="Pages">{nav}</nav><main class="block">{strip(ctx)}{body}</main></div></body></html>"""


def render(module: Any, ctx: Any, file: str, **current: Any) -> str:
    STACK[:] = [Block()]
    CURRENT.clear()
    CURRENT.update(file=file, site=ctx.site, **current)
    module.render(ctx)
    return STACK[0].html()


def write(name: str, text: str) -> None:
    (OUT / name).write_text(text, encoding="utf-8")


def fault_explorer(base: Any) -> str:
    starts = [140, 145, 147, 150, 155, 160]
    cards, lags, caught, total = [], {}, 0, 0
    for s in C.SITES:
        for f, label in C.FAULTS.items():
            for d in starts:
                t0 = state.analysis_for(COSTS, (s, f, d))["triage"][s]
                total += 1
                if t0["cause"] == EXPECTED[f]:
                    lag = t0["first"][t0["cause"]] - d
                    caught += 1
                    lags.setdefault(label, []).append(lag)
                    when = "the same day it started" if lag <= 0 else f"{lag} day{'s' if lag != 1 else ''} after it started"
                    result = f"Caught on {fdate(day_to_date(t0['first'][t0['cause']]))}, {when}. Diagnosis: {t0['cause_label']}."
                elif t0["cause"] != "healthy":
                    result = f"Flagged as {t0['cause_label']}, not the fault you picked."
                else:
                    result = "Not caught yet."
                cards.append(
                    f"<div class='fault-card' data-key='{s}|{f}|{d}' hidden><div class='sandbox'><b>Fault test at {esc(site_label(s))}:</b> {esc(label)}, starting "
                    f"{fdate(day_to_date(d))}. {esc(result)}</div><div class='readouts'><div><div class='label'>Status</div><div class='value'>{esc(t0['status'])}</div>"
                    f"<div class='sub'>{esc(t0['cause_label'])}</div></div><div><div class='label'>At stake</div><div class='value'>{usd(t0['stake_week'])} a week</div>"
                    f"<div class='sub'>if nothing is done</div></div><div><div class='label'>Business case, last 4 weeks</div><div class='value'>{t0['delivered_28']:.0%}</div>"
                    f"<div class='sub'>of target</div></div></div><p class='lede'><b>{esc(t0['headline'])}</b></p><p><b>Next:</b> {esc(t0['action'])}</p></div>"
                )
    sweep = "".join(f"<tr><td>{esc(k)}</td><td class='num'>{min(v)} to {max(v)} days</td></tr>" for k, v in lags.items())
    opts = lambda items: "".join(f"<option value='{k}'>{esc(v)}</option>" for k, v in items)
    days = [(d, fdate(day_to_date(d))) for d in starts]
    return f"""<h2 class='page'>Test a fault</h2><p class='lede'>Pick a site, a fault and the day it starts. Every result was computed by the same
monitor as the live app, which isn't told what you picked: it has to find it. {caught} of {total} runs were caught as the right cause.</p>
<div class='pick'><label>Site<select id='fs'>{opts([(s, site_label(s)) for s in C.SITES])}</select></label>
<label>Fault<select id='ff'>{opts(list(C.FAULTS.items()))}</select></label>
<label>Starts on<select id='fd'>{opts(days)}</select></label></div>{"".join(cards)}
<h3 class='sec'>How fast each fault is caught, across every site and start day</h3>
<div class='scroll'><table class='t'><thead><tr><th>Fault</th><th class='num'>Caught after</th></tr></thead><tbody>{sweep}</tbody></table></div>
<script>
const pick = () => {{ const k = [fs.value, ff.value, fd.value].join('|');
  document.querySelectorAll('.fault-card').forEach(c => c.hidden = c.dataset.key !== k); }};
[fs, ff, fd].forEach(el => el.addEventListener('change', pick));
fs.value = 'A'; ff.value = 'heater'; fd.value = '147'; pick();
</script>"""


CSS = """
@font-face { font-family: "IBM Plex Sans"; src: url("fonts/IBMPlexSans-Regular.ttf"); font-weight: 400; }
@font-face { font-family: "IBM Plex Sans"; src: url("fonts/IBMPlexSans-Medium.ttf"); font-weight: 500; }
@font-face { font-family: "IBM Plex Sans"; src: url("fonts/IBMPlexSans-SemiBold.ttf"); font-weight: 600; }
@font-face { font-family: "IBM Plex Sans Condensed"; src: url("fonts/IBMPlexSansCondensed-Medium.ttf"); font-weight: 500; }
@font-face { font-family: "IBM Plex Sans Condensed"; src: url("fonts/IBMPlexSansCondensed-SemiBold.ttf"); font-weight: 600; }
@font-face { font-family: "IBM Plex Mono"; src: url("fonts/IBMPlexMono-Regular.ttf"); font-weight: 400; }
:root { --ink: #1C2A33; --steel: #6A7882; --rule: #D3D9DD; --canvas: #F2F4F5; --panel: #FFFFFF; --info: #2F6690; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--canvas); color: var(--ink); font: 16px/1.6 "IBM Plex Sans", "Helvetica Neue", Arial, sans-serif; -webkit-font-smoothing: antialiased; }
a { color: var(--info); }
code, pre { font-family: "IBM Plex Mono", Menlo, monospace; }
.side { position: fixed; inset: 0 auto 0 0; width: 280px; overflow-y: auto; background: var(--panel); border-right: 1px solid var(--rule); padding: 18px 20px 28px; }
.side summary { font: 600 1.15rem "IBM Plex Sans Condensed", sans-serif; cursor: default; list-style: none; margin-bottom: 14px; }
.side summary::-webkit-details-marker { display: none; }
.side-h { font: 600 0.95rem "IBM Plex Sans Condensed", sans-serif; margin: 18px 0 6px; }
.sites, .dl { display: grid; gap: 4px; }
.site-link, .dl a { display: block; padding: 5px 9px; border: 1px solid var(--rule); border-radius: 2px; text-decoration: none; color: var(--ink); font-size: 0.92rem; background: var(--panel); }
.site-link.on { background: var(--ink); color: #fff; border-color: var(--ink); }
.small { color: var(--steel); font-size: 0.84rem; line-height: 1.5; margin: 12px 0 0; }
.main { margin-left: 280px; min-height: 100vh; }
nav.top { position: sticky; top: 0; z-index: 10; display: flex; flex-wrap: wrap; gap: 2px; padding: 10px 24px; background: var(--panel); border-bottom: 1px solid var(--rule); }
nav.top a { padding: 5px 10px; border-radius: 2px; color: var(--ink); text-decoration: none; font-size: 0.93rem; }
nav.top a:hover { background: #F2F4F5; }
nav.top a[aria-current] { background: #E9EDEF; font-weight: 600; }
.block { max-width: 1220px; margin: 0 auto; padding: 26px clamp(16px, 3vw, 44px) 80px; }
.block p { margin: 0 0 1rem; }
.block ul, .block ol { margin: 0 0 1rem; padding-left: 1.3rem; }
.row { display: grid; margin: 0 0 1rem; align-items: start; }
.col > :last-child { margin-bottom: 0; }
.caption { color: var(--steel); font-size: 0.85rem; margin: 0.2rem 0 1rem; }
.chart { margin: 0.4rem 0 1.2rem; background: transparent; }
.graph svg { width: 100%; height: auto; display: block; margin: 0.5rem 0 1rem; }
.btn { display: inline-block; padding: 7px 14px; border: 1px solid var(--rule); border-radius: 2px; background: var(--panel); color: var(--ink); text-decoration: none; font-weight: 500; font-size: 0.93rem; margin: 0 0 1rem; }
.btn.primary { background: var(--ink); color: #fff; border-color: var(--ink); }
.btn.wide { display: block; text-align: center; margin: 0 0 4px; }
details.exp { border: 1px solid var(--rule); border-radius: 2px; background: var(--panel); margin: 0 0 1rem; }
details.exp summary { padding: 9px 14px; cursor: pointer; font-weight: 500; }
details.exp .exp-body { padding: 4px 14px 12px; }
hr { border: 0; border-top: 1px solid var(--rule); margin: 1.4rem 0; }
.sel { display: grid; gap: 4px; margin: 0 0 1rem; font-size: 0.9rem; color: var(--steel); }
.sel select, .pick select { font: inherit; color: var(--ink); padding: 7px 10px; border: 1px solid var(--rule); border-radius: 2px; background: #E9EDEF; }
.seg { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 0.4rem 0 1rem; }
.seg-label { color: var(--steel); font-size: 0.9rem; width: 100%; }
.seg-btn { padding: 5px 12px; border: 1px solid var(--rule); border-radius: 2px; text-decoration: none; color: var(--ink); background: var(--panel); font-size: 0.9rem; }
.seg-btn.on { background: #E9EDEF; border-color: var(--steel); font-weight: 600; }
iframe.scene { width: 100%; border: 0; display: block; margin: 0 0 1rem; }
.notice { border-left: 3px solid var(--info); background: var(--panel); padding: 10px 14px; margin: 0 0 1rem; }
.pick { display: flex; flex-wrap: wrap; gap: 12px; margin: 0.5rem 0 1rem; }
.pick label { display: grid; gap: 4px; color: var(--steel); font-size: 0.9rem; }
.pick select { background: var(--panel); min-width: 220px; }
.tour-bar { display: flex; flex-wrap: wrap; gap: 10px 16px; align-items: center; justify-content: space-between; background: var(--panel); border: 1px solid var(--rule); border-left: 3px solid var(--ink); padding: 10px 14px; margin: 0 0 1.2rem; }
.tour-bar .btn { margin: 0; }
@media (max-width: 900px) {
  .side { position: static; width: auto; border-right: 0; border-bottom: 1px solid var(--rule); }
  .side details:not([open]) summary::after { content: " (menu)"; color: var(--steel); font-weight: 400; }
  .side summary { cursor: pointer; }
  .main { margin-left: 0; }
  .row { grid-template-columns: minmax(0, 1fr) !important; }
}
"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for sub in ("assets", "files"):
        shutil.rmtree(OUT / sub, ignore_errors=True)
    for old in OUT.glob("*.html"):
        old.unlink()
    (OUT / "assets" / "fonts").mkdir(parents=True)
    (OUT / "files").mkdir()
    for f in (ROOT / "static" / "fonts").glob("*"):
        shutil.copy(f, OUT / "assets" / "fonts" / f.name)
    shutil.copy(Path(plotly.__file__).parent / "package_data" / "plotly.min.js", OUT / "assets" / "plotly.min.js")
    (OUT / "assets" / "site.css").write_text(CSS, encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    built = []
    for key, module, label, pattern in PAGES:
        for s in C.SITES if key in PER_SITE else ["B"]:
            ctx = make_ctx(s)
            name = pattern.format(s=s.lower())
            if key == "gate":
                body = render(module, ctx, name)
                opts = CURRENT.get("seen_options", [])
                links = {
                    o: ("upgrade-gate.html" if i == 0 else f"upgrade-gate-{re.sub(r'[^a-z0-9]+', '-', str(o).lower()).strip('-')}.html")
                    for i, o in enumerate(opts)
                }
                for o in opts:
                    variant = links[o]
                    write(variant, shell(label, render(module, ctx, variant, segment=o, segment_links=links), key, s, ctx))
                    built.append(variant)
                continue
            write(name, shell(label, render(module, ctx, name), key, s, ctx))
            built.append(name)

    gate_links = {}
    for i, step in enumerate(STEPS, start=1):
        s = step.get("site", "B")
        ctx = make_ctx(s)
        module = next(m for k, m, _, _ in PAGES if k == step["page"])
        name = f"tour-{i}.html"
        extra = {}
        if step["page"] == "gate":
            render(gate, ctx, name)
            opts = CURRENT.get("seen_options", [])
            gate_links = {
                o: ("upgrade-gate.html" if j == 0 else f"upgrade-gate-{re.sub(r'[^a-z0-9]+', '-', str(o).lower()).strip('-')}.html")
                for j, o in enumerate(opts)
            }
            extra = {"segment": step.get("cand"), "segment_links": gate_links}
        body = render(module, ctx, name, **extra)
        prev = f"tour-{i - 1}.html" if i > 1 else "index.html"
        nxt = f"tour-{i + 1}.html" if i < len(STEPS) else "index.html"
        bar = (
            f"<div class='tour-bar'><div><span class='count'>Guided tour, step {i} of {len(STEPS)}</span> &nbsp;<span class='title'>{esc(step['title'])}</span>"
            f"<div>{esc(step.get('line', ''))}</div></div><div><a class='btn' href='{prev}'>Back</a> <a class='btn primary' href='{nxt}'>"
            f"{'Next' if i < len(STEPS) else 'Finish'}</a> <a class='btn' href='index.html'>End the tour</a></div></div>"
        )
        write(name, shell(f"Guided tour, step {i}", bar + body, step["page"], s, ctx))
        built.append(name)

    base = make_ctx("B")
    write("fault-test.html", shell("Test a fault", fault_explorer(base), "", "B", base))
    built.append("fault-test.html")
    FILES["files/exec-summary.pdf"] = base.pdf
    fleet_obj = state.fleet_for(None)
    for x in C.SITES:
        FILES[f"files/renewal-pack-site-{x.lower()}.pdf"] = build_renewal_pack(base.analysis, fleet_obj, x)
    for name, data in FILES.items():
        (OUT / name).parent.mkdir(parents=True, exist_ok=True)
        (OUT / name).write_bytes(data)
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e6
    print(json.dumps({"pages": len(built), "files": len(FILES), "size_mb": round(size, 1), "out": str(OUT)}))


if __name__ == "__main__":
    main()
