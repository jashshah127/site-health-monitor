"""Root-cause triage: which check fired, what it means, who acts and what it's worth.

Five checks run every day on rolling windows (see monitor.daily). The highest-priority check firing on
the as-of date sets the site's cause. Each cause has a narrative builder that turns the evidence into a
headline, findings, what's been ruled out, a next action and the facts a customer note may use.
Early calls outrank everything: a site with them is marked Stop, whatever its savings.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import pandas as pd

from . import config as C
from .simulate import day_to_date

PRIORITY = ("safety", "sensor", "inputs", "heating", "plant")
LABEL = {
    "safety": "Early calls: cleaning safety",
    "sensor": "Sensor drift",
    "inputs": "New product (model drift)",
    "heating": "Plant change: cold caustic wash",
    "plant": "Plant change: low CIP flow",
    "healthy": "None",
}
STATUS = {
    "safety": "Stop",
    "sensor": "Action",
    "inputs": "Upgrade ready",
    "heating": "Customer action",
    "plant": "Customer action",
    "healthy": "Healthy",
}

Evidence = dict[str, str]


def fdate(d) -> str:
    return f"{d:%b} {d.day}"


def usd(x: float) -> str:
    return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


def finding(text: str) -> Evidence:
    return {"kind": "finding", "text": text}


def ruled_out(text: str) -> Evidence:
    return {"kind": "ruled_out", "text": text}


def _calls(k: int) -> str:
    return "no early calls" if k == 0 else f"{k} early call{'s' if k != 1 else ''}"


def checks(g: pd.DataFrame) -> dict[str, pd.Series]:
    """Each check's daily verdict from the start of monitoring. g is one site's daily metrics, indexed by day."""
    mon = g.loc[C.MONITOR_FROM_DAY :]
    return {
        "safety": mon["early_7d"] > C.EARLY_LIMIT,
        "sensor": mon["ks_3d"] > C.KNOWN_STATE_LIMIT,
        "inputs": mon["novel_7d"] > C.NOVEL_LIMIT,
        "heating": mon["temp_14d"] < C.TEMP_LIMIT,
        "plant": (mon["tau_14d"] > C.TAU_LIMIT) & (mon["flow_14d"] < C.FLOW_LIMIT),
    }


def detect(g: pd.DataFrame) -> tuple[str, dict[str, int | None]]:
    """The cause on the as-of date, and the first day each check fired."""
    fired = checks(g)
    first = {k: (int(v[v].index[0]) if v.any() else None) for k, v in fired.items()}
    cause = next((k for k in PRIORITY if bool(fired[k].iloc[-1])), "healthy")
    return cause, first


@dataclass
class SiteFrame:
    """Everything a narrative needs about one site on the as-of date."""

    site: str
    cfg: dict
    g: pd.DataFrame  # daily metrics, indexed by day
    sd: pd.DataFrame  # this site's endpoint decisions
    cycles: pd.DataFrame  # this site's cycles
    first: dict
    case_week: float
    gate_row: pd.Series  # v2.1's shadow-replay result at this site
    fleet: Any  # for models and references

    @property
    def last(self) -> pd.Series:
        return cast(pd.Series, self.g.loc[C.AS_OF_DAY])

    @property
    def last7(self) -> float:
        return float(self.g.loc[C.AS_OF_DAY - 6 :, "usd"].sum())

    @property
    def share7(self) -> float:
        return self.last7 / self.case_week

    @property
    def ships(self) -> bool:
        return bool(self.gate_row["passes"])

    @property
    def v21_gain(self) -> float:
        return float(self.gate_row["diff_week"]) if self.ships else 0.0

    @property
    def v21_early(self) -> int:
        return int(self.gate_row["early_cand"])

    @property
    def sensor_ok(self) -> bool:
        return float(self.last["ks_3d"]) <= C.KNOWN_STATE_LIMIT

    @property
    def flow_ok(self) -> bool:
        return float(self.last["flow_14d"]) >= C.FLOW_LIMIT

    def when(self, detected: int, start: int) -> str:
        lag = detected - start
        return "the day it launched" if lag <= 0 else ("the next day" if lag == 1 else f"{lag} days after launch")


def _safety(f: SiteFrame) -> dict:
    sd = f.sd
    early = sd["baseline_min"] < sd["t_true"]
    recent = sd[(sd["day"] > C.AS_OF_DAY - 7) & early]
    prod = (recent if len(recent) else sd[early])["product"].mode().iat[0]
    launch = int(sd.loc[sd["product"] == prod, "day"].min())
    ps = sd[(sd["product"] == prod) & (sd["mode"] == "v1")]
    k_p, n_p = int((ps["baseline_min"] < ps["t_true"]).sum()), len(ps)
    others = int(early[sd["day"] >= launch].sum()) - k_p
    sig = float(f.cycles.loc[f.cycles["product"] == prod, "signature"].median())
    abstains = not bool(f.fleet.models["v2.1"].familiar([sig])[0])
    novel = float(f.last["novel_7d"])
    evidence = [
        finding(
            f"{prod} launched {fdate(day_to_date(launch))}. Its spectral signature is outside anything the model was tuned on: "
            f"{novel:.0%} of cycles last week."
        )
        if novel > C.NOVEL_LIMIT
        else finding(f"{prod} launched {fdate(day_to_date(launch))}."),
        finding(f"Verified early calls: {k_p} of {n_p} {prod} cleaning steps, flagged {f.when(f.first['safety'], launch)}."),
        ruled_out("No early calls on the other products.")
        if others == 0
        else finding(f"{others} early calls on other products, under review."),
    ]
    if f.sensor_ok and f.flow_ok:
        evidence.append(ruled_out("Sensor zero and CIP flow are normal, so the sensor and the plant aren't the cause."))
    v21 = (
        f"Our updated model, v2.1, doesn't recognize {prod} either, so it keeps it on the timer until we've collected validated "
        f"{prod} runs and retrained."
        if abstains
        else f"Our updated model, v2.1, will have to pass our upgrade check on {prod} before it runs it."
    )
    return {
        "headline": f"Cleans are ending too early: {k_p} of {n_p} {prod} steps since it launched. Stop and move {prod} to the timer recipe.",
        "evidence": evidence,
        "action": (
            f"Move {prod} to the timer recipe today and take a validation swab on the next {prod} clean. "
            + (
                f"v2.1 hasn't seen {prod} either, so it abstains and keeps it on the timer until validated {prod} runs are collected "
                "and it's retrained."
                if abstains
                else f"v2.1 has to pass the gate on {prod} before it takes over."
            )
        ),
        "next_action": f"Stop: {prod} to the timer recipe today",
        "stake_week": 0.0,
        "facts": {
            "product": prod,
            "launch": fdate(day_to_date(launch)),
            "early_k": str(k_p),
            "early_n": str(n_p),
            "others": "No early calls on your other products" if others == 0 else f"{others} early calls on other products, under review",
            "v21": v21,
        },
    }


def _sensor(f: SiteFrame) -> dict:
    g, last = f.g, f.last
    ks_now = float(last["ks_3d"])
    rise = ks_now - float(g["ks_3d"].loc[C.AS_OF_DAY - 7])
    noise_up = float(g.loc[C.AS_OF_DAY - 6 :, "noise_ratio"].median()) - 1.0
    stake = max(0.0, f.case_week - f.last7)
    shut = f.cfg.get("next_shutdown")
    shut_txt = fdate(shut) if shut else "next"
    alert = fdate(day_to_date(f.first["sensor"]))
    return {
        "headline": f"Last week's savings were {f.share7:.0%} of the business case. The model is fine; the sensor's zero has drifted.",
        "evidence": [
            finding(
                f"Fresh water should read 0.00. Since the alert on {alert} it has climbed to {ks_now:.2f}, up {rise:.2f} in the last week."
            ),
            finding(f"Sensor noise is up {noise_up:.0%}, which fits a fouled optical window."),
            ruled_out(
                "A higher zero makes the line look dirtier than it is, so the v1 rule holds every rinse longer. It fails safe: no early calls."
            ),
            ruled_out("Product signatures and CIP flow are normal, which rules out the product and the plant."),
        ],
        "action": (
            f"Clean the sensor window at the {shut_txt} shutdown, the first chance to open the line. For the long run, v2.1 corrects "
            f"for this drift on its own: on this site's last {_replay_weeks()} weeks it saved {usd(f.v21_gain)} a week more than "
            f"today, with {_calls(f.v21_early)}."
        ),
        "next_action": f"Clean sensor window at the {shut_txt} shutdown",
        "stake_week": stake,
        "facts": {
            "zero": f"{ks_now:.2f} (it should read 0.00)",
            "alert_date": alert,
            "shutdown": shut_txt,
            "restore": usd(stake),
            "interim": usd(f.v21_gain),
        },
    }


def _inputs(f: SiteFrame) -> dict:
    refs = f.fleet.refs[f.site]
    recent = f.cycles[f.cycles["day"] > C.AS_OF_DAY - 28]
    outside = (recent["signature"] < refs["sig_lo"]) | (recent["signature"] > refs["sig_hi"])
    prod = recent.loc[outside, "product"].mode().iat[0]
    prod_cycles = f.cycles[f.cycles["product"] == prod]
    launch = int(prod_cycles["day"].min())
    rule = f.cfg.get("fixed_recipe") or {}
    mitig = rule.get("from_day") if rule.get("product") == prod else None
    exposed = f.sd[(f.sd["product"] == prod) & (f.sd["mode"] == "v1")]
    k_exp, n_exp = int((exposed["baseline_min"] < exposed["t_true"]).sum()), len(exposed)
    since = f.sd[f.sd["day"] >= (mitig or launch)]
    k_since = int((since["baseline_min"] < since["t_true"]).sum())
    gain = float(f.fleet.models["v2.1"].sensor_gain([prod_cycles["signature"].median()])[0])
    detected = min(x for x in (f.first["inputs"], f.first["safety"]) if x is not None)
    contained = (
        (
            f"{prod} moved to the timer recipe on {fdate(day_to_date(mitig))}. "
            + ("No early calls since." if k_since == 0 else f"{k_since} early calls since.")
        )
        if mitig
        else "Still on the v1 rule."
    )
    return {
        "headline": f"The sensor reads {prod} at about {gain:.0%} of its true residue, so the v1 rule called it clean too early.",
        "evidence": [
            finding(
                f"{prod} launched {fdate(day_to_date(launch))}. Its spectral signature is outside anything the model was tuned on: "
                f"{float(f.last['novel_7d']):.0%} of cycles last week."
            ),
            finding(f"Verified early calls: {k_exp} of {n_exp} {prod} cleaning steps, flagged {f.when(detected, launch)}."),
            ruled_out(contained) if mitig and k_since == 0 else finding(contained),
            finding(f"Fixing it is worth about {usd(f.v21_gain)} a week: that is what v2.1 adds on this site."),
        ],
        "action": (
            f"Start v2.1, trained on {prod} runs, on one line, with a validation swab after each {prod} clean for the first two "
            f"weeks. On this site's last {_replay_weeks()} weeks it made {_calls(f.v21_early)} and saved {usd(f.v21_gain)} a week "
            "more than today."
        ),
        "next_action": f"Start v2.1 trial for {prod}",
        "stake_week": f.v21_gain,
        "status": None if f.ships else STATUS["sensor"],
        "facts": {
            "product": prod,
            "launch": fdate(day_to_date(launch)),
            "early_k": str(k_exp),
            "early_n": str(n_exp),
            "mitigation": fdate(day_to_date(mitig)) if mitig else "not yet",
            "gate_early": str(f.v21_early),
            "gain_week": usd(f.v21_gain),
        },
    }


def _heating(f: SiteFrame) -> dict:
    temp, setp = float(f.last["temp_14d"]), C.TEMP_SET["caustic_wash"]
    recent = f.sd[f.sd["day"] > C.AS_OF_DAY - 14]
    ratio = (recent["tau_fit"] / recent["phase"].map(f.fleet.refs[f.site]["tau"])).groupby(recent["phase"]).median()
    slower = float(ratio["caustic_wash"]) - 1.0
    rinses_ok = bool((ratio.drop("caustic_wash") < C.TAU_LIMIT).all())
    stake = max(0.0, f.case_week - f.last7)
    evidence = [
        finding(
            f"Caustic temperature has averaged {temp:.0f}°C over the last two weeks against a {setp:.0f}°C setpoint. "
            f"Flagged {fdate(day_to_date(f.first['heating']))}."
        )
    ]
    if rinses_ok and f.flow_ok:
        evidence.append(ruled_out("Only the caustic step slowed; the rinses and CIP flow are normal, so it's heating, not the pump."))
    evidence += [
        ruled_out("No early calls, a normal sensor zero and familiar product signatures: this is the plant, not the model."),
        finding(f"Last week's savings were {f.share7:.0%} of the business case."),
    ]
    return {
        "headline": (
            f"Caustic washes run {slower:.0%} slower because the caustic is {setp - temp:.0f}°C below its setpoint. "
            "The model is calling endpoints correctly."
        ),
        "evidence": evidence,
        "action": (
            f"Ask maintenance to check the caustic heater and its temperature control. Restoring {setp:.0f}°C is worth about "
            f"{usd(stake)} a week, and a colder wash also cleans less effectively."
        ),
        "next_action": "Maintenance: check the caustic heater",
        "stake_week": stake,
        "facts": {"temp": f"{temp:.0f}°C", "setpoint": f"{setp:.0f}°C", "slower": f"{slower:.0%}", "restore": usd(stake)},
    }


def _plant(f: SiteFrame) -> dict:
    last = f.last
    flow_down, slower, temp = 1.0 - float(last["flow_14d"]), float(last["tau_14d"]) - 1.0, float(last["temp_14d"])
    recent = f.sd[f.sd["day"] > C.AS_OF_DAY - 14]
    worst = recent.iloc[int((recent["t_true"] / recent["fixed_min"]).to_numpy().argmax())]
    stake = max(0.0, f.case_week - f.last7)
    phase = C.PHASE_LABEL[worst["phase"]].lower()
    return {
        "headline": f"Rinses run {slower:.0%} slower because CIP flow is down {flow_down:.0%}. The model is calling endpoints correctly.",
        "evidence": [
            finding(f"Flow has slid steadily and washout time has stretched with it. Flagged {fdate(day_to_date(f.first['plant']))}."),
            ruled_out("No early calls, a normal sensor zero and familiar product signatures: this is the plant, not the model."),
            ruled_out(f"Caustic temperature is steady at {temp:.0f}°C, so heating isn't the cause either."),
            finding(f"Last week's savings were {f.share7:.0%} of the business case."),
            finding(
                f"The timer recipe's safety margin is thinning: the slowest {phase} in the last two weeks needed "
                f"{worst['t_true']:.1f} of its {worst['fixed_min']:.0f} minutes."
            ),
        ],
        "action": f"Ask maintenance to check the CIP supply pump. Restoring flow is worth about {usd(stake)} a week and protects the timer recipe's margin.",
        "next_action": "Maintenance: check the CIP supply pump",
        "stake_week": stake,
        "facts": {
            "flow_down": f"{flow_down:.0%}",
            "slower": f"{slower:.0%}",
            "restore": usd(stake),
            "worst_phase": phase,
            "worst_min": f"{worst['t_true']:.1f}",
            "timer_min": f"{worst['fixed_min']:.0f}",
            "temp": f"{temp:.0f}°C",
        },
    }


def _healthy(f: SiteFrame) -> dict:
    k_all = int((f.sd["baseline_min"] < f.sd["t_true"]).sum())
    delivered_28 = float(f.g.loc[C.AS_OF_DAY - 27 :, "usd"].sum()) / (4 * f.case_week)
    return {
        "headline": f"Delivering {delivered_28:.0%} of the business case. Sensor, inputs and plant are all normal.",
        "evidence": [
            ruled_out(f"{'No' if k_all == 0 else k_all} early calls in {C.N_WEEKS} weeks."),
            ruled_out("Sensor zero, product signatures, caustic temperature and CIP flow stayed inside their normal ranges."),
            finding(f"v2.1 passed the upgrade gate here: {usd(f.v21_gain)} a week more than today."),
        ],
        "action": "Start the v2.1 trial: two weeks on one line, with automatic rollback.",
        "next_action": f"Start v2.1 trial (+{usd(f.v21_gain)} a week)",
        "stake_week": 0.0,
        "facts": {"share": f"{delivered_28:.0%}", "gain_week": usd(f.v21_gain)},
    }


NARRATIVES: dict[str, Callable[[SiteFrame], dict]] = {
    "safety": _safety,
    "sensor": _sensor,
    "inputs": _inputs,
    "heating": _heating,
    "plant": _plant,
    "healthy": _healthy,
}


def _detected(cause: str, first: dict[str, int | None]) -> int | None:
    """The first day a check tied to the current cause fired. A new product can trip early calls before its signature check."""
    if cause == "healthy":
        return None
    related = (first[cause], first["safety"]) if cause == "inputs" else (first[cause],)
    days = [d for d in related if d is not None]
    return min(days) if days else None


def _replay_weeks() -> int:
    return C.REPLAY_WEEKS[1] - C.REPLAY_WEEKS[0] + 1


def triage(fleet: Any, day: pd.DataFrame, case: dict[str, float], gates: dict) -> dict[str, dict]:
    """One diagnosis per site: cause, status, headline, evidence, next action, value at stake and note facts."""
    g21 = gates["v2.1"]["sites"].set_index("site")
    as_of = day_to_date(C.AS_OF_DAY)
    out = {}
    for s, cfg in fleet.sites.items():
        g = day[day["site"] == s].set_index("day").sort_index()
        cause, first = detect(g)
        f = SiteFrame(
            s, cfg, g, fleet.dec[fleet.dec["site"] == s], fleet.cycles[fleet.cycles["site"] == s], first, case[s], g21.loc[s], fleet
        )
        last28 = g.loc[C.AS_OF_DAY - 27 :]
        story = NARRATIVES[cause](f)
        out[s] = {
            "site": s,
            "cause": cause,
            "cause_label": LABEL[cause],
            "status": story.pop("status", None) or STATUS[cause],
            "case_week": f.case_week,
            "last7": f.last7,
            "delivered_7": f.share7,
            "delivered_28": float(last28["usd"].sum()) / (4 * f.case_week),
            "early_28_k": int(last28["early"].sum()),
            "early_28_n": int(last28["n"].sum()),
            "renewal_days": (C.SITES[s]["renewal"] - as_of).days,
            "first": first,
            "detected": _detected(cause, first),
            "v21_gain": f.v21_gain,
            **story,
            "stake_week": float(round(story["stake_week"])),  # whole dollars, so site values add up to the total
            "facts": {
                "site": f"{cfg['name']} ({cfg['industry']}, {cfg['region']})",
                "week_ending": fdate(as_of),
                "savings": usd(f.last7),
                "share": f"{f.share7:.0%}",
                "replay_weeks": str(_replay_weeks()),
                **story["facts"],
            },
        }
    return out
