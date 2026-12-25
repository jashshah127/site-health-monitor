"""Data intake: read a pilot site's raw exports, put them on one clock, and find the data problems before a model does.

Works on the pilot-data package layout: sites.csv, historian/ (local-time CSV in each site's dialect), laminar/
(UTC sensor feed), scada/ (batch reports), qa/ and cmms/. Every finding carries evidence a plant engineer can check.
If the package includes an answer key (truth/injected_events.csv), the report scores itself against it.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

NUMERIC = ("FLOW_M3H", "TEMP_C", "COND_MSCM")
STEPS = ("PRE_RINSE", "CAUSTIC_WASH", "FINAL_RINSE")
GAP_S = 10  # a 5 s feed with a hole longer than this is missing data
LAG_S = 10  # a clock this far off misaligns every reading with its step
FIX = "Fix before modeling"
AUTO = "Handled automatically"
ASK = "Check with the plant"


@dataclass
class Finding:
    site: str
    check: str
    severity: str
    start: str
    end: str
    evidence: str
    action: str
    kind: str  # matches the answer key's kind, e.g. "data: clock offset"


def _utc(local: pd.Series, tz: str) -> pd.Series:
    return pd.to_datetime(local).dt.tz_localize(tz, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")


def _stamp(ts: pd.Timestamp, tz: str) -> str:
    return ts.tz_convert(tz).strftime("%b %d, %H:%M").replace(" 0", " ")


def _zones(sites: pd.DataFrame) -> dict[str, str]:
    return {str(k): str(v) for k, v in sites["timezone"].items()}


def _day(ts: pd.Timestamp, tz: str = "UTC") -> str:
    return ts.tz_convert(tz).strftime("%b %d").replace(" 0", " ")


def read_historian(root: Path, meta: pd.Series) -> tuple[pd.DataFrame, dict]:
    files = sorted((root / "historian").glob(f"{meta.historian_tag_prefix.lower().replace('.', '_')}_*.csv"))
    raw = pd.concat(
        [pd.read_csv(f, sep=meta.historian_csv_separator, decimal=meta.historian_decimal, dtype=str) for f in files], ignore_index=True
    )
    raw.columns = [c.split(".")[-1] if "." in c else c for c in raw.columns]
    df = pd.DataFrame({"ts_utc": _utc(pd.to_datetime(raw["Timestamp"], format=meta.historian_timestamp_format), meta.timezone)})
    df["STEP_ID"] = pd.to_numeric(raw["STEP_ID"], errors="coerce")
    text = {}
    for c in NUMERIC:
        vals = raw[c].str.replace(",", ".", regex=False) if meta.historian_decimal == "," else raw[c]
        df[c] = pd.to_numeric(vals, errors="coerce")
        bad = raw[c][df[c].isna() & raw[c].notna()]
        if len(bad):
            text[c] = (len(bad), str(bad.mode().iloc[0]), df.ts_utc[bad.index].min(), df.ts_utc[bad.index].max())
    info = {"files": len(files), "rows": len(df), "text": text}
    return df.sort_values("ts_utc").reset_index(drop=True), info


def read_sensor(root: Path, meta: pd.Series) -> tuple[pd.DataFrame, dict]:
    parts = []
    for f in sorted((root / "laminar").glob(f"{meta.sensor_device.lower()}_*.parquet")):
        p = pd.read_parquet(f, columns=["ts_utc", "gateway_seq", "residue_index"])
        p["file_row"] = np.arange(len(p))
        p["file"] = f.name
        parts.append(p)
    df = pd.concat(parts, ignore_index=True)
    info = {"files": len(parts), "rows": len(df)}
    return df, info


def load_scada(root: Path, sites: pd.DataFrame) -> pd.DataFrame:
    sc = pd.read_csv(root / "scada" / "cip_batch_reports.csv")
    parts = []
    zones = _zones(sites)
    for s, grp in sc[sc.step.isin(STEPS)].groupby("site"):
        g = grp.copy()
        g["step_start_utc"] = _utc(g.step_start_local, zones[str(s)])
        g["step_end_utc"] = _utc(g.step_end_local, zones[str(s)])
        parts.append(g)
    return pd.concat(parts)


def _holes(ts: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Stretches inside [start, end] with no sample for longer than GAP_S."""
    t = ts[(ts >= start) & (ts <= end)]
    edges = [start, *t.tolist(), end]
    return [(a, b) for a, b in itertools.pairwise(edges) if (b - a).total_seconds() > GAP_S]


def check_gaps(s: str, tz: str, hist: pd.DataFrame, steps: pd.DataFrame) -> list[Finding]:
    holes = []
    for _, r in steps.iterrows():
        holes += _holes(hist.ts_utc, r.step_start_utc, r.step_end_utc)
    merged: list[list[pd.Timestamp]] = []
    for a, b in sorted(holes):
        if merged and (a - merged[-1][1]).total_seconds() <= 120:  # one outage that spans a transfer or two cycles
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out = []
    for a, b in merged:
        ends = steps.step_end_utc.where(steps.step_end_utc < b, b)
        starts = steps.step_start_utc.where(steps.step_start_utc > a, a)
        overlap = (ends - starts).dt.total_seconds().clip(lower=0)
        missing = int(overlap.sum() // 5)
        out.append(
            Finding(
                s,
                "Historian gap",
                FIX,
                str(a),
                str(b),
                f"No historian rows from {_stamp(a, tz)} to {_stamp(b, tz)}: about {missing} samples missing inside running CIP steps",
                "Backfill from the historian archive, or drop these steps from training and scoring",
                "data: historian gap",
            )
        )
    return out


def check_text(s: str, tz: str, info: dict) -> list[Finding]:
    return [
        Finding(
            s,
            "Text in a numeric tag",
            AUTO,
            str(a),
            str(b),
            f"{n} {c} values read '{example}' instead of a number ({_stamp(a, tz)})",
            "Read as missing; ask the plant whether the transmitter or the network dropped out",
            "data: text in numeric column",
        )
        for c, (n, example, a, b) in info["text"].items()
    ]


def check_frozen(s: str, tz: str, hist: pd.DataFrame) -> list[Finding]:
    wash = hist[hist.STEP_ID == 2].copy()
    run = (wash.ts_utc.diff().dt.total_seconds() > 60).cumsum()
    stuck = [g for _, g in wash.groupby(run) if len(g) >= 24 and g.TEMP_C.notna().all() and g.TEMP_C.nunique() == 1]
    out = []
    by_day: dict[object, list[pd.DataFrame]] = {}
    for g in stuck:
        by_day.setdefault(g.ts_utc.iloc[0].tz_convert(tz).date(), []).append(g)
    for runs in by_day.values():
        a, b = runs[0].ts_utc.iloc[0], runs[-1].ts_utc.iloc[-1]
        mins = sum(len(g) for g in runs) * 5 // 60
        n = f"{len(runs)} caustic washes" if len(runs) > 1 else "a caustic wash"
        out.append(
            Finding(
                s,
                "Frozen transmitter",
                FIX,
                str(a),
                str(b),
                f"TEMP_C held at exactly {runs[0].TEMP_C.iloc[0]:.2f} °C through {n} on {_day(a, tz)} ({mins} minutes); a live reading always moves",
                "Treat as missing; the heater check can't run on those washes",
                "data: frozen tag",
            )
        )
    return out


def check_sensor_feed(s: str, sensor: pd.DataFrame) -> tuple[list[Finding], pd.DataFrame]:
    out = []
    dup = sensor[sensor.duplicated("gateway_seq", keep="first")]
    if len(dup):
        bursts = (dup.gateway_seq.diff() != 1).cumsum()
        for _, g in dup.groupby(bursts):
            a, b = g.ts_utc.min(), g.ts_utc.max()
            out.append(
                Finding(
                    s,
                    "Duplicate readings",
                    AUTO,
                    str(a),
                    str(b),
                    f"{len(g)} readings sent twice (same gateway sequence numbers), {_day(a)}",
                    "Deduplicated on gateway_seq",
                    "data: duplicate readings",
                )
            )
    late = []
    for _, f in sensor.drop_duplicates("gateway_seq").groupby("file"):
        f = f.sort_values("file_row")
        behind = f.ts_utc < f.ts_utc.cummax() - pd.Timedelta(hours=1)
        if behind.any():
            late.append(f[behind])
    for g in late:
        a, b = g.ts_utc.min(), g.ts_utc.max()
        out.append(
            Finding(
                s,
                "Late upload",
                AUTO,
                str(a),
                str(b),
                f"{len(g)} readings from {_day(a)} arrived out of order at the end of the file",
                "Sorted by gateway sequence",
                "data: late batch",
            )
        )
    clean = sensor.drop_duplicates("gateway_seq").sort_values("gateway_seq").reset_index(drop=True)
    return out, clean


def clock_lags(sensor: pd.DataFrame, steps: pd.DataFrame) -> pd.DataFrame:
    """Each pre-rinse starts when product-laden water reaches the sensor: the residue index jumps from near zero.
    The gap between that jump and the PLC's step change is the clock difference between the two systems."""
    ts = sensor.ts_utc.dt.tz_convert(None).to_numpy("datetime64[ns]")
    idx = sensor.residue_index.to_numpy()
    order = np.argsort(ts, kind="stable")
    ts, idx = ts[order], idx[order]
    rows = []
    for _, r in steps[steps.step == "PRE_RINSE"].iterrows():
        t0 = np.datetime64(r.step_start_utc.tz_convert(None), "ns")
        lo, hi = np.searchsorted(ts, t0 - np.timedelta64(120, "s")), np.searchsorted(ts, t0 + np.timedelta64(180, "s"))
        w = idx[lo:hi]
        jump = np.nonzero((w[1:] > 8) & (w[:-1] < 3))[0]
        if len(jump):
            rows.append({"cycle_start": r.step_start_utc, "lag_s": float((ts[lo + jump[0] + 1] - t0) / np.timedelta64(1, "s"))})
    return pd.DataFrame(rows)


def check_clock(s: str, tz: str, lags: pd.DataFrame) -> list[Finding]:
    if lags.empty:
        return []
    off = lags.lag_s.abs() > LAG_S
    out = []
    first = lags.cycle_start.min()
    for _, g in lags[off].groupby((off != off.shift()).cumsum()[off]):
        a, b, med = g.cycle_start.min(), g.cycle_start.max(), g.lag_s.median()
        since = "the start of this export" if a == first else _day(a, tz)
        out.append(
            Finding(
                s,
                "Clock offset",
                FIX,
                str(a),
                str(b),
                f"Sensor readings land {med:+.0f} s from the PLC's step changes on {len(g)} cycles, from {since} to {_day(b, tz)}. "
                "A nearest-time join still matches every reading on the 5 s grid, just to the wrong row",
                f"Shift those readings by {-med:+.0f} s; ask IT when the gateway's clock was fixed",
                "data: clock offset",
            )
        )
    return out


def check_swabs(root: Path, sites: pd.DataFrame) -> list[Finding]:
    f = root / "qa" / "atp_swabs.csv"
    if not f.exists():
        return []
    qa = pd.read_csv(f)
    out = []
    zones = _zones(sites)
    for (site, _batch), g in qa.groupby(["site", "batch_id"]):
        s = str(site)
        med = qa[qa.site == s].rlu.median()
        for _, r in g.iterrows():
            others = g[g.location != r.location]
            if r.rlu > max(300, 10 * med) and (others.result == "PASS").all() and len(others):
                when = _utc(pd.Series([r.sampled_local]), zones[s]).iloc[0]
                out.append(
                    Finding(
                        s,
                        "Probable typo in QA",
                        ASK,
                        str(when),
                        "",
                        f"{r.location}: {r.rlu} RLU while the other swabs from that clean passed and the site's median is {med:.0f}. Reads like an extra zero",
                        "Confirm with QA before counting it as a failed clean",
                        "data: transcription error",
                    )
                )
    return out


def check_tags(root: Path, sites: pd.DataFrame) -> list[Finding]:
    f = root / "cmms" / "work_orders.csv"
    if not f.exists():
        return []
    wo = pd.read_csv(f)
    out = []
    prefix = {str(k): str(v) for k, v in sites["historian_tag_prefix"].items()}
    for site, g in wo.groupby("site"):
        s = str(site)
        tags = sorted({t for d in g.description for t in re.findall(r"\b[A-Z]{1,3}-\d{3}\b", d)})
        if tags:
            out.append(
                Finding(
                    s,
                    "Tag mapping needed",
                    ASK,
                    "",
                    "",
                    f"Work orders name {', '.join(tags)}; the historian names {prefix[s]}.*. No mapping between them was supplied",
                    "Ask the plant for its instrument list so maintenance history lines up with signals",
                    "info",
                )
            )
    return out


CLUES = {
    "Clock offset": ("ntp", "clock"),
    "Frozen transmitter": ("flat", "stuck", "frozen"),
    "Historian gap": ("network", "comms", "historian"),
}


def cross_check(root: Path, findings: list[Finding]) -> None:
    """Point each finding at the work order that explains it, when there is one within a few days."""
    f = root / "cmms" / "work_orders.csv"
    if not f.exists():
        return
    wo = pd.read_csv(f)
    wo["day"] = pd.to_datetime(wo.opened).dt.tz_localize("UTC")
    for x in findings:
        words = CLUES.get(x.check)
        if not words or not x.start:
            continue
        end = pd.Timestamp(x.end or x.start)
        near = wo[
            (wo.site == x.site) & ((wo.day - end).abs() <= pd.Timedelta(days=3)) & wo.description.str.lower().str.contains("|".join(words))
        ]
        if len(near):
            r = near.iloc[0]
            x.evidence += f". Maintenance log, {r.day:%b %d}: \u201c{r.description}\u201d".replace(" 0", " ")


def score(root: Path, sites: pd.DataFrame, findings: list[Finding], window: tuple[pd.Timestamp, pd.Timestamp]) -> dict | None:
    f = root / "truth" / "injected_events.csv"
    if not f.exists():
        return None
    ev = pd.read_csv(f)
    ev = ev[ev.kind.str.startswith("data")].copy()
    day_only = ev.start.astype(str).str.len() == 10

    zones = _zones(sites)

    def when(v: object, site: str) -> str:  # answer-key times carry an offset, or are the site's local time
        if not isinstance(v, str) or not v:
            return ""
        t = pd.Timestamp(v)
        return str(t.tz_convert("UTC") if t.tzinfo else t.tz_localize(zones[site]).tz_convert("UTC"))

    ev["a"] = pd.to_datetime([when(v, str(x)) for v, x in zip(ev.start, ev.site, strict=True)], utc=True)
    ev["b"] = pd.to_datetime([when(v, str(x)) for v, x in zip(ev.end, ev.site, strict=True)], utc=True)
    ev["b"] = ev.b.fillna(ev.a)
    ev.loc[day_only, "a"] = ev.loc[day_only, "a"] - pd.Timedelta(hours=12)  # a calendar day, in any of the sites' time zones
    ev.loc[day_only, "b"] = ev.loc[day_only, "b"] + pd.Timedelta(hours=36)
    lo, hi = window
    ev = ev[(ev.b >= lo) & (ev.a <= hi)]
    scored = [x for x in findings if x.kind != "info"]
    pad = pd.Timedelta(minutes=30)
    explained, hits = set(), []
    for _, e in ev.iterrows():
        inside = [
            i
            for i, x in enumerate(scored)
            if x.site == e.site and x.kind == e.kind and pd.Timestamp(x.start) <= e.b + pad and pd.Timestamp(x.end or x.start) >= e.a - pad
        ]
        explained.update(inside)
        hits.append({"site": e.site, "kind": e.kind.replace("data: ", ""), "start": str(e.start)[:16], "found": bool(inside)})
    return {"injected": len(ev), "found": sum(h["found"] for h in hits), "false_alarms": len(scored) - len(explained), "detail": hits}


def intake_report(root: str | Path) -> dict:
    root = Path(root)
    sites = pd.read_csv(root / "sites.csv").set_index("site")
    scada = load_scada(root, sites)
    findings: list[Finding] = []
    sources, lags_all, spans = [], {}, []
    for s in map(str, sites.index):
        meta = sites.loc[[s]].iloc[0]
        tz = str(meta.timezone)
        hist, hinfo = read_historian(root, meta)
        sensor, sinfo = read_sensor(root, meta)
        steps = scada[scada.site == s]
        steps = steps[(steps.step_start_utc >= hist.ts_utc.min()) & (steps.step_end_utc <= hist.ts_utc.max())]
        spans += [hist.ts_utc.min(), hist.ts_utc.max()]
        feed, clean = check_sensor_feed(s, sensor)
        lags = clock_lags(clean, steps)
        lags_all[s] = lags
        findings += check_gaps(s, tz, hist, steps) + check_text(s, tz, hinfo) + check_frozen(s, tz, hist) + feed + check_clock(s, tz, lags)
        sep = "semicolon" if meta.historian_csv_separator == ";" else "comma"
        sources += [
            {
                "site": s,
                "system": "Plant historian",
                "files": hinfo["files"],
                "rows": hinfo["rows"],
                "clock": f"local, {tz}",
                "format": f"{sep}-separated, decimal {'comma' if meta.historian_decimal == ',' else 'point'}, "
                f"dates like {pd.Timestamp('2026-11-04 17:30:00').strftime(str(meta.historian_timestamp_format))}",
            },
            {
                "site": s,
                "system": "Laminar sensor feed",
                "files": sinfo["files"],
                "rows": sinfo["rows"],
                "clock": "UTC",
                "format": "Parquet",
            },
        ]
    findings += check_swabs(root, sites) + check_tags(root, sites)
    cross_check(root, findings)
    window = (min(spans), max(spans))
    sc = score(root, sites, findings, window)
    order = {FIX: 0, ASK: 1, AUTO: 2}
    findings.sort(key=lambda x: (order[x.severity], x.site, x.start))
    return {
        "window": [str(window[0]), str(window[1])],
        "sources": sources,
        "findings": [asdict(x) for x in findings],
        "score": sc,
        "lags": {s: lg.assign(cycle_start=lg.cycle_start.astype(str)).to_dict("records") for s, lg in lags_all.items() if not lg.empty},
        "systems": 2 + sum((root / d).exists() for d in ("scada", "qa", "cmms", "mes")),
    }
