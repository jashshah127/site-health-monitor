"""Plotly figures. Each takes data and returns a figure; color is reserved for whatever is abnormal."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from shm import config as C
from shm.simulate import day_to_date

from .components import site_label
from .theme import ADVISORY, ALARM, FONT_NARROW, INFO, INK, QUIET, STEEL, TONE, tone

SHORT = {"sensor": "sensor drift", "inputs": "new product", "plant": "low flow", "heating": "cold caustic", "safety": "early calls"}
LIMIT = "rgba(194,65,45,0.55)"


def _finish(fig: go.Figure, height: int, legend_bottom: bool = False, legend_y: float = -0.18) -> go.Figure:
    fig.update_layout(template="shm", height=height)
    if legend_bottom:
        fig.update_layout(legend={"y": legend_y, "yanchor": "top"})
    return fig


def target_chart(week: pd.DataFrame, tri: dict, height: int = 400) -> go.Figure:
    """Weekly savings against target. Healthy sites stay gray; the rest take their status color, with a marker where it was flagged."""
    fig = go.Figure()
    flags: list[tuple[pd.Timestamp, str, str]] = []
    order = sorted(C.SITES, key=lambda s: tone(tri[s]) != "healthy")  # healthy first, so problems draw on top
    for s in order:
        w, key = week[week["site"] == s], tone(tri[s])
        quiet = key == "healthy"
        fig.add_scatter(
            x=w["week_start"],
            y=100 * w["delivered"],
            mode="lines+markers",
            name=site_label(s),
            line={"color": TONE[key], "width": 1.6 if quiet else 2.6},
            marker={"size": 4 if quiet else 5},
            hovertemplate="%{y:.0f}% of target<extra>" + C.SITES[s]["name"] + "</extra>",
        )
        if not quiet and tri[s]["first"].get(tri[s]["cause"]) is not None:
            x = pd.Timestamp(day_to_date(tri[s]["first"][tri[s]["cause"]]))
            fig.add_shape(type="line", x0=x, x1=x, y0=0, y1=1, yref="paper", line={"color": TONE[key], "width": 1, "dash": "dot"})
            flags.append((x, f"{C.SITES[s]['name']}: {SHORT[tri[s]['cause']]}", TONE[key]))
    # Labels alternate between two rows above the data, so neighbouring flags never overlap on a narrow screen
    for i, (x, text, color) in enumerate(sorted(flags)):
        fig.add_annotation(
            x=x,
            y=0.995 if i % 2 == 0 else 0.925,
            yref="paper",
            text=text,
            showarrow=False,
            xanchor="left",
            yanchor="top",
            xshift=4,
            bgcolor="rgba(255,255,255,0.85)",
            font={"size": 12, "color": color},
        )
    span = [week["week_start"].min(), week["week_start"].max()]
    fig.add_scatter(
        x=span,
        y=[100, 100],
        mode="lines",
        name="Target (business case)",
        hoverinfo="skip",
        line={"color": STEEL, "width": 1.2, "dash": "dot"},
    )
    top = max(132.0, float(100 * week["delivered"].max()) * 1.16)  # headroom so the flag labels sit above every line
    fig.update_yaxes(title_text="% of target", range=[0, top], tickvals=list(range(0, int(top // 20) * 20 + 1, 20)))
    fig.update_layout(title={"text": "Weekly savings against each site's target"}, hovermode="x unified")
    return _finish(fig, height, legend_bottom=True)


def site_savings(w: pd.DataFrame, t: dict, height: int = 300) -> go.Figure:
    key = tone(t)
    colors = [TONE[key] if (key != "healthy" and d < 0.9) else QUIET for d in w["delivered"]]
    fig = go.Figure()
    fig.add_bar(
        x=w["week_start"],
        y=w["usd"],
        name="Savings delivered",
        marker_color=colors,
        hovertemplate="%{y:$,.0f}<extra>Week of %{x|%b %d}</extra>",
    )
    fig.add_scatter(
        x=w["week_start"],
        y=w["case_usd"],
        name="Business case",
        mode="lines",
        line={"color": INK, "dash": "dot", "width": 1.4},
        hoverinfo="skip",
    )
    fig.update_yaxes(title_text="$ per week", tickprefix="$", separatethousands=True)
    fig.update_layout(title={"text": "Weekly savings; weeks under 90% of the business case are colored"}, showlegend=False)
    return _finish(fig, height)


def checks_grid(g: pd.DataFrame, w: pd.DataFrame, t: dict, height: int = 560) -> go.Figure:
    """The five checks over time. The series behind this site's cause is colored; the rest stay gray."""
    key, cause = tone(t), t["cause"]
    hi = lambda causes: TONE[key] if cause in causes else QUIET
    fig = make_subplots(
        rows=2,
        cols=2,
        vertical_spacing=0.2,
        horizontal_spacing=0.09,
        subplot_titles=(
            "Sensor zero: fresh water should read 0",
            "Cycles with an unfamiliar product signature",
            "Washout time, CIP flow and caustic temperature (1.0 = normal)",
            "Verified early calls",
        ),
    )
    fig.add_scatter(
        x=g["date"], y=g["ks"], mode="markers", marker={"size": 3, "color": "#C3CBD0"}, name="Daily zero", showlegend=False, row=1, col=1
    )
    fig.add_scatter(
        x=g["date"],
        y=g["ks_3d"],
        mode="lines",
        line={"color": hi({"sensor"}), "width": 2},
        name="3-day mean",
        showlegend=False,
        row=1,
        col=1,
    )
    fig.add_hline(y=C.KNOWN_STATE_LIMIT, line_dash="dot", line_color=LIMIT, line_width=1.4, row=1, col=1)
    fig.add_bar(
        x=w["week_start"], y=100 * w["novel"], marker_color=hi({"inputs", "safety"}), name="Unfamiliar", showlegend=False, row=1, col=2
    )
    fig.add_hline(y=100 * C.NOVEL_LIMIT, line_dash="dot", line_color=LIMIT, line_width=1.4, row=1, col=2)
    fig.add_scatter(
        x=w["week_start"],
        y=w["tau"],
        mode="lines+markers",
        line={"color": hi({"plant", "heating"}), "width": 2},
        marker={"size": 4},
        name="Washout time",
        row=2,
        col=1,
    )
    fig.add_scatter(
        x=w["week_start"],
        y=w["flow"],
        mode="lines",
        line={"color": hi({"plant"}) if cause == "plant" else STEEL, "width": 1.8, "dash": "dash"},
        name="CIP flow",
        row=2,
        col=1,
    )
    fig.add_scatter(
        x=w["week_start"],
        y=w["temp"],
        mode="lines",
        line={"color": hi({"heating"}) if cause == "heating" else STEEL, "width": 1.8, "dash": "dot"},
        name="Caustic temperature",
        row=2,
        col=1,
    )
    fig.add_bar(
        x=w["week_start"],
        y=100 * w["early_rate"],
        marker_color=TONE["safety"] if w["early"].sum() else QUIET,
        name="Early calls",
        showlegend=False,
        row=2,
        col=2,
    )
    fig.add_hline(y=100 * C.EARLY_LIMIT, line_dash="dot", line_color=LIMIT, line_width=1.4, row=2, col=2)
    for (r, c), title in {(1, 1): "residue index", (1, 2): "% of cycles", (2, 1): "vs normal", (2, 2): "% of steps"}.items():
        fig.update_yaxes(title_text=title, row=r, col=c)
    fig.update_annotations(font={"size": 13, "family": FONT_NARROW}, xanchor="left", x=None)
    for ann, x in zip(fig.layout.annotations, (0.0, 0.545, 0.0, 0.545), strict=False):
        ann.x = x
    return _finish(fig, height, legend_bottom=True)


def cycle_chart(steps: list[dict], dd: pd.DataFrame, today_label: str, t: dict, height: int = 760) -> go.Figure:
    """One cleaning cycle: the spectral sensor plus flow, temperature and conductivity, with each endpoint call."""
    key, cause = tone(t), t["cause"]
    reading = TONE[key] if cause in ("sensor", "inputs", "safety") else QUIET
    flow_c = ADVISORY if cause == "plant" else STEEL
    temp_c = ADVISORY if cause == "heating" else STEEL
    fig = make_subplots(
        rows=4,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.05,
        row_heights=[0.4, 0.2, 0.2, 0.2],
        subplot_titles=(
            "Spectral sensor: residue index, log scale",
            "Flow, m³ per hour",
            "Temperature, °C",
            "Conductivity, mS/cm, log scale",
        ),
    )
    off, early_any = 0.0, False
    for i, p in enumerate(steps):
        x, r = p["t"] + off, dd.loc[p["phase"]]
        if p["phase"] == "caustic_wash":
            fig.add_vrect(x0=off, x1=off + p["fixed_min"], fillcolor="rgba(28,42,51,0.03)", line_width=0, layer="below", row="all", col=1)
        fig.add_annotation(
            x=off + p["fixed_min"] / 2,
            y=0.97,
            xref="x",
            yref="y domain",
            text=C.PHASE_LABEL[p["phase"]],
            showarrow=False,
            font={"size": 12, "color": STEEL, "family": FONT_NARROW},
            yanchor="top",
        )
        fig.add_scatter(
            x=x,
            y=np.clip(p["y"], 0.05, None),
            mode="lines",
            line={"color": reading, "width": 1},
            name="Sensor reading",
            legendgroup="s",
            showlegend=i == 0,
            row=1,
            col=1,
        )
        fig.add_scatter(
            x=x,
            y=p["c"],
            mode="lines",
            line={"color": INK, "width": 2},
            name="True residue (simulation)",
            legendgroup="c",
            showlegend=i == 0,
            row=1,
            col=1,
        )
        fig.add_scatter(x=x, y=p["flow"], mode="lines", line={"color": flow_c, "width": 1.2}, showlegend=False, row=2, col=1)
        fig.add_scatter(x=x, y=p["temp"], mode="lines", line={"color": temp_c, "width": 1.2}, showlegend=False, row=3, col=1)
        fig.add_scatter(x=x, y=p["cond"], mode="lines", line={"color": STEEL, "width": 1.2}, showlegend=False, row=4, col=1)
        early = float(r["baseline_min"]) < float(r["t_true"])
        early_any |= early
        for xv, color, dash in (
            (r["t_true"], INK, "solid"),
            (r["baseline_min"], ALARM if early else STEEL, "dash"),
            (r["v2.1_min"], INFO, "dash"),
        ):
            fig.add_vline(x=off + float(xv), line_color=color, line_dash=dash, line_width=2, row=1, col=1)
        off += p["fixed_min"]
    fig.add_hline(y=C.CLEAN_THRESHOLD, line_dash="dot", line_color=STEEL, line_width=1.2, row=1, col=1)
    for name, color, dash in (
        ("Actually clean", INK, "solid"),
        (today_label, ALARM if early_any else STEEL, "dash"),
        ("v2.1 call", INFO, "dash"),
    ):
        fig.add_scatter(x=[None], y=[None], mode="lines", line={"color": color, "dash": dash, "width": 2}, name=name, row=1, col=1)
    fig.update_yaxes(
        type="log", range=[np.log10(0.05), np.log10(150)], tickvals=[0.1, 1, 10, 100], ticktext=["0.1", "1", "10", "100"], row=1, col=1
    )
    fig.update_yaxes(type="log", range=[np.log10(0.2), np.log10(150)], tickvals=[0.5, 5, 50], ticktext=["0.5", "5", "50"], row=4, col=1)
    fig.update_xaxes(title_text="minutes from the start of the cycle, each step shown at its full timer length", row=4, col=1)
    fig.update_annotations(font={"size": 12})
    return _finish(fig, height, legend_bottom=True, legend_y=-0.1)


def split_timeline(height: int = 220) -> go.Figure:
    fig = go.Figure()
    colors = {"Train": "#C2CBD0", "Calibrate the safety margin": "#7F8C95", "Shadow replay": INFO}
    names = list(C.MODELS)
    for m in names[::-1]:
        cfg = C.MODELS[m]
        for label, (a, b) in (
            ("Train", cfg["fit_weeks"]),
            ("Calibrate the safety margin", cfg["calib_weeks"]),
            ("Shadow replay", C.REPLAY_WEEKS),
        ):
            start, end = pd.Timestamp(day_to_date((a - 1) * 7)), pd.Timestamp(day_to_date(b * 7))
            fig.add_bar(
                y=[m],
                x=[(end - start) / pd.Timedelta(milliseconds=1)],
                base=[start],
                orientation="h",
                marker_color=colors[label],
                name=label,
                legendgroup=label,
                showlegend=(m == names[-1]),
                hovertemplate=f"{label}: weeks {a} to {b}<extra>{m}</extra>",
            )
    fig.update_xaxes(type="date")
    fig.update_layout(title={"text": "Train, calibrate, then judge each model on six weeks it never saw"}, bargap=0.35, barmode="overlay")
    return _finish(fig, height)


def replay_bars(gt: pd.DataFrame, cand: str, height: int = 340) -> go.Figure:
    names = [C.SITES[s]["name"] for s in gt["site"]]
    fig = go.Figure()
    fig.add_bar(
        x=names, y=gt["usd_week_base"], name="Today (production)", marker_color=QUIET, hovertemplate="%{y:$,.0f} a week<extra>Today</extra>"
    )
    fig.add_bar(
        x=names,
        y=gt["usd_week_cand"],
        name=cand,
        marker_color=[INFO if p else ALARM for p in gt["passes"]],
        hovertemplate="%{y:$,.0f} a week<extra>" + cand + "</extra>",
    )
    fig.update_layout(barmode="group", title={"text": "Savings per week in the replay"})
    fig.update_yaxes(title_text="$ per week", tickprefix="$", separatethousands=True)
    return _finish(fig, height, legend_bottom=True, legend_y=-0.14)


def parity_box(r: pd.DataFrame, tri: dict, height: int = 330) -> go.Figure:
    fig = go.Figure()
    for s in C.SITES:
        fig.add_box(
            y=r.loc[r["site"] == s, "gap"], name=C.SITES[s]["name"], marker_color=TONE[tone(tri[s])], boxpoints=False, line_width=1.5
        )
    fig.add_hline(y=0, line_dash="dot", line_color=STEEL, line_width=1.2)
    fig.update_yaxes(title_text="minutes, v2.1 minus v1")
    fig.update_layout(title={"text": "Gap between the two models on the same steps; below 0, v2.1 ends the step sooner"}, showlegend=False)
    return _finish(fig, height)


def bridge_chart(
    bridge: dict, colors: list[str], title: str, start: str = "Target", end: str = "Delivered", height: int = 340
) -> go.Figure:
    """A savings bridge. colors gives each step's fill; totals are ink. Steps are drawn as floating bars so each can take its own color."""
    labels = [start] + [s.get("short", s["label"]).replace("\n", "<br>") for s in bridge["steps"]] + [end]
    base, y, fills, text, levels = [0.0], [float(bridge["target"])], [INK], [f"${bridge['target']:,.0f}"], [float(bridge["target"])]
    run = float(bridge["target"])
    for step, color in zip(bridge["steps"], colors, strict=True):
        v = float(step["value"])
        base.append(run if v >= 0 else run + v)
        y.append(abs(v))
        fills.append(color if v < 0 else QUIET)
        text.append(f"+${v:,.0f}" if v >= 0 else f"-${abs(v):,.0f}")
        run += v
        levels.append(run)
    base.append(0.0)
    y.append(float(bridge["actual"]))
    fills.append(INK)
    text.append(f"${bridge['actual']:,.0f}")
    fig = go.Figure(
        go.Bar(
            x=labels,
            y=y,
            base=base,
            marker_color=fills,
            text=text,
            textposition="outside",
            cliponaxis=False,
            textfont={"color": INK, "size": 12},
            hoverinfo="skip",
            width=0.6,
        )
    )
    for i, level in enumerate(levels):
        fig.add_shape(type="line", x0=i + 0.3, x1=i + 0.7, y0=level, y1=level, line={"color": "#B5BEC4", "width": 1})
    fig.update_yaxes(tickprefix="$", separatethousands=True, rangemode="tozero", range=[0, max(bridge["target"], bridge["actual"]) * 1.14])
    fig.update_layout(title={"text": title}, showlegend=False, bargap=0.4)
    return _finish(fig, height)


def clock_chart(lags: list[dict], limit: float, height: int = 300) -> go.Figure:
    """Seconds between the sensor seeing a pre-rinse arrive and the PLC starting it, cycle by cycle."""
    df = pd.DataFrame(lags)
    df["when"] = pd.to_datetime(df.cycle_start)
    off = df.lag_s.abs() > limit
    fig = go.Figure()
    fig.add_hrect(y0=-limit, y1=limit, fillcolor="#E9EDEF", line_width=0, layer="below")
    fig.add_trace(
        go.Scatter(
            x=df.when[~off],
            y=df.lag_s[~off],
            mode="markers",
            name="In step",
            marker={"color": QUIET, "size": 6},
            hovertemplate="%{y:+.0f} s<extra>%{x|%b %d}</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=df.when[off],
            y=df.lag_s[off],
            mode="markers",
            name="Clock off",
            marker={"color": TONE["plant"], "size": 6},
            hovertemplate="%{y:+.0f} s<extra>%{x|%b %d}</extra>",
        )
    )
    fig.update_yaxes(title_text="sensor minus PLC, s", zeroline=True, zerolinecolor="#C7D0D5")
    fig.update_layout(
        title={"text": f"Each dot is one cycle; inside the gray band (±{limit:.0f} s) the two clocks agree"}, showlegend=False
    )
    return _finish(fig, height)
