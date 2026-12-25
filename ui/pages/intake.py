"""Data intake: a pilot site's raw exports, read and checked before any model sees them."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from shm.intake import AUTO, FIX, LAG_S, intake_report

from ..charts import clock_chart
from ..components import esc, heading, pill, readouts, section, table
from ..state import Ctx

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "pilot-sample"
SEVERITY = {FIX: "sensor", AUTO: "healthy"}  # anything else is a question for the plant
LABEL = {FIX: "Fix before modeling", AUTO: "Handled"}


@st.cache_data(show_spinner="Reading the pilot site's exports...")
def live_report(folder: str) -> dict:
    return intake_report(folder)


def load(folder: Path) -> dict:
    saved = folder / "intake_report.json"
    if saved.exists() and not st.session_state.get("intake_live"):
        return json.loads(saved.read_text(encoding="utf-8"))
    return live_report(str(folder))


def render(ctx: Ctx) -> None:
    r = load(SAMPLE)
    st.markdown(
        heading(
            "Data intake",
            "A pilot starts with a messy handover: local-time historian exports in each country's format, a UTC sensor feed, "
            "batch reports, QA and maintenance logs. This reads them raw, puts every system on one clock and finds the problems "
            "before a model learns from them.",
        ),
        unsafe_allow_html=True,
    )
    f = pd.DataFrame(r["findings"])
    rows, files = sum(x["rows"] for x in r["sources"]), sum(x["files"] for x in r["sources"])
    lo, hi = pd.Timestamp(r["window"][0]), pd.Timestamp(r["window"][1])
    shown = f.drop_duplicates(["site", "check"])  # historian gaps show as one line per site, so count what the table shows
    fix, auto = int((shown.severity == FIX).sum()), int((shown.severity == AUTO).sum())
    ask = len(shown) - fix - auto
    sc = r["score"]
    cells = [
        ("Read", f"{rows:,} rows", f"{files} files from {r['systems']} systems"),
        ("Window", f"{lo:%b %d} to {hi - pd.Timedelta(hours=12):%b %d}".replace(" 0", " "), "two months of the pilot package"),
        ("Found", f"{fix} to fix", f"{auto} handled automatically, {ask} to check with the plant"),
    ]
    if sc:
        cells.append(
            ("Against the answer key", f"{sc['found']} of {sc['injected']}", f"planted issues found, {sc['false_alarms']} false alarms")
        )
    st.markdown(readouts(cells), unsafe_allow_html=True)

    st.markdown(section("What it found"), unsafe_allow_html=True)

    def row(x: pd.Series, evidence: str) -> list[str]:
        label, key = LABEL.get(x.severity, "Ask the plant"), SEVERITY.get(x.severity, "plant")
        return [pill(label, key), esc(x.site), f"<b>{esc(x.check)}</b>", evidence, esc(x.action)]

    gaps = f[f.check == "Historian gap"]
    zones = {x["site"]: x["clock"].split(", ")[1] for x in r["sources"] if x["clock"].startswith("local")}
    body = []
    for _, x in f.iterrows():
        if x.check != "Historian gap":
            body.append(row(x, esc(x.evidence)))
        elif x.name == gaps[gaps.site == x.site].index[0]:  # one line per site; every gap is listed below the table
            g = gaps[gaps.site == x.site]
            tz = zones.get(x.site, "UTC")
            days = ", ".join(dict.fromkeys(pd.Timestamp(t).tz_convert(tz).strftime("%b %d").replace(" 0", " ") for t in g.start))
            missing = sum(int(e.split("about ")[1].split(" ")[0]) for e in g.evidence)
            n = f"{len(g)} stretch{'es' if len(g) > 1 else ''}"
            body.append(row(x, esc(f"{n} with no historian rows inside running CIP steps ({days}): about {missing} samples missing")))
    st.markdown(table(["Severity", "Site", "Check", "Evidence", "What to do"], body, [13, 7, 13, 45, 22]), unsafe_allow_html=True)
    with st.expander(f"Every historian gap ({len(gaps)})"):
        st.markdown(
            table(["Site", "Evidence"], [[esc(x.site), esc(x.evidence)] for x in gaps.itertuples()], [10, 90]), unsafe_allow_html=True
        )

    clock = f[f.check == "Clock offset"]
    if len(clock):
        s = clock.site.iloc[0]
        st.markdown(section(f"The clock nobody noticed: Site {s}"), unsafe_allow_html=True)
        st.markdown(
            "Every pre-rinse starts when product-laden water reaches the sensor, so the residue index jumps from near zero. "
            "The gap between that jump and the PLC's step change measures the difference between the two clocks.",
            unsafe_allow_html=True,
        )
        st.plotly_chart(clock_chart(r["lags"][s], LAG_S), width="stretch", config={"displayModeBar": False})

    st.markdown(section("What it read"), unsafe_allow_html=True)
    src = [
        [f"Site {esc(x['site'])}", esc(x["system"]), f"{x['files']}", f"{x['rows']:,}", esc(x["clock"]), esc(x["format"])]
        for x in r["sources"]
    ]
    st.markdown(
        table(["Site", "System", "Files", "Rows", "Clock", "Format"], src, [9, 20, 8, 12, 21, 30], numeric=(2, 3)), unsafe_allow_html=True
    )
    st.caption("Plus SCADA batch reports for the expected step times, QA swabs and maintenance work orders.")

    if sc:
        st.markdown(section("Scored against the answer key"), unsafe_allow_html=True)
        st.markdown(
            f"This package was generated with planted data problems and an answer key, which a real plant would never have. "
            f"In this window the intake found {sc['found']} of {sc['injected']}, with {sc['false_alarms']} false alarms. "
            "On the full 26-week package it finds 37 of 37.",
            unsafe_allow_html=True,
        )
        kinds = pd.DataFrame(sc["detail"]).groupby(["site", "kind"]).agg(planted=("found", "size"), found=("found", "sum")).reset_index()
        st.markdown(
            table(
                ["Site", "Planted problem", "Planted", "Found"],
                [[f"Site {esc(k.site)}", esc(k.kind.capitalize()), f"{k.planted}", f"{k.found}"] for k in kinds.itertuples()],
                [14, 50, 18, 18],
                numeric=(2, 3),
            ),
            unsafe_allow_html=True,
        )
    left, _ = st.columns([1.4, 3])
    with left:
        st.button("Run it again on the files", on_click=lambda: st.session_state.update(intake_live=True), width="content")
    st.caption("Same check from the command line: python -m shm intake data/pilot-sample")
