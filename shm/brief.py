"""Executive summary: where the fleet stands, in plain words. pdf.py renders it on one page.

It reads the same triage, upgrade gate and savings ledger as the other tabs, so every number matches
them. The summary paragraph can be rewritten by AI; the same number check applies.
"""

from __future__ import annotations

from . import config as C
from .bridge import fleet_bridge
from .llm import call_claude
from .simulate import day_to_date
from .triage import fdate, usd

WORDS = {0: "no", 1: "one", 2: "two", 3: "three", 4: "four"}
STATUS = {  # plain status, text color, tint. Color means abnormal: a healthy site stays gray.
    "healthy": ("On track", "#55626B", "#ECEFF1"),
    "sensor": ("Needs a fix", "#A3361F", "#F7E3DF"),
    "inputs": ("Upgrade ready", "#285A80", "#E2EBF3"),
    "plant": ("Customer action", "#8A5A12", "#F5EBDA"),
    "heating": ("Customer action", "#8A5A12", "#F5EBDA"),
    "safety": ("Stopped for safety", "#7E1B11", "#F3DCD8"),
}
LINE = {"healthy": "#9AA5AD", "sensor": "#C2412D", "inputs": "#2F6690", "plant": "#B7791F", "heating": "#B7791F", "safety": "#8F1F14"}
ISSUE = {
    "sensor": "a dirty sensor at {}",
    "inputs": "a new product at {}",
    "plant": "a worn pump at {}",
    "heating": "a cold caustic wash at {}",
    "safety": "early cleans at {}",
}
EXEC_SYSTEM = (
    "You edit a status summary of a clean-in-place fleet for company executives. Rewrite it in plain words a "
    "non-engineer understands, as one paragraph. Keep every fact, number and date, and keep the order: safety, savings "
    "against target, the biggest renewal risk, what is ready. Do not add any new claim, number, date or reassurance, and "
    "do not drop anything. Refer to the updated model as v2.1. No bullet points, headings or exclamation marks."
)


def date_y(d) -> str:
    return f"{d:%b} {d.day}, {d.year}"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def build_brief(analysis: dict) -> dict:
    day, tri = analysis["day"], analysis["triage"]
    g21 = analysis["gates"]["v2.1"]["sites"].set_index("site")
    as_of = day_to_date(C.AS_OF_DAY)
    last28 = day[day["day"] > C.AS_OF_DAY - 28]
    saved = float(last28["usd"].sum())
    share = saved / (4 * sum(analysis["case"].values()))
    early_4w, steps_4w = int(last28["early"].sum()), int(last28["n"].sum())
    early_all = day.groupby("site")["early"].sum()

    sites = []
    for s, t in tri.items():
        cfg, f, cause = C.SITES[s], t["facts"], t["cause"]
        ships = bool(g21.loc[s, "passes"])
        if cause == "healthy":
            k = int(early_all[s])
            going = f"Working as planned at {t['delivered_28']:.0%} of target. " + (
                f"No cleans have ended early in {C.N_WEEKS} weeks." if k == 0 else f"{k} cleans ended early in {C.N_WEEKS} weeks."
            )
            doing = f"Start a v2.1 trial on one line; it adds about {usd(t['v21_gain'])} a week." if ships else "No change needed."
        elif cause == "sensor":
            going = (
                "A dirty sensor window makes the line look dirtier than it is, so rinses run longer than they need to. "
                f"Safe, but it wastes water and line time. Savings fell to {t['delivered_7']:.0%} of target last week."
            )
            doing = f"Clean the sensor window at the {f['shutdown']} shutdown." + (
                " v2.1 corrects for the next fouling on its own." if ships else ""
            )
        elif cause == "inputs":
            going = (
                f"The new {f['product']}, launched {f['launch']}, fooled the old model into ending {f['early_k']} cleaning steps "
                f"too early. Since {f['mitigation']} it has run on the standard timer: safe, but those savings are on hold."
            )
            doing = (
                f"Start v2.1, trained on {f['product']}, on one line, with a validation swab after each clean."
                if ships
                else f"Keep {f['product']} on the timer until a retrained model passes the checks."
            )
        elif cause == "plant":
            going = (
                f"The customer's cleaning pump is wearing out. Flow is down {f['flow_down']}, so every rinse takes longer. "
                "Our model is working correctly."
            )
            doing = "Ask the customer's maintenance team to check the pump."
        elif cause == "heating":
            going = (
                f"The customer's caustic heater is running cold: {f['temp']} against a {f['setpoint']} setpoint, so washes "
                "take longer. Our model is working correctly."
            )
            doing = "Ask the customer's maintenance team to check the caustic heater."
        else:
            going = (
                f"The new {f['product']}, launched {f['launch']}, fooled the old model into ending {f['early_k']} of "
                f"{f['early_n']} cleaning steps too early."
            )
            doing = f"Move {f['product']} to the timer recipe today, then collect validated runs to retrain."
        key = "sensor" if (cause == "inputs" and not ships) else cause
        label, ink, tint = STATUS[key]
        sites.append(
            {
                "site": s,
                "name": cfg["name"],
                "industry": cfg["industry"],
                "cause": cause,
                "status": label,
                "ink": ink,
                "tint": tint,
                "line": LINE[key],
                "going": going,
                "doing": doing,
                "stake": t["stake_week"],
                "worth": usd(t["stake_week"]) if t["stake_week"] else "",
                "renewal_date": cfg["renewal"],
                "renewal": f"{date_y(cfg['renewal'])} ({t['renewal_days']} days)",
                "renewal_days": t["renewal_days"],
                "share7": f"{t['delivered_7']:.0%}",
                "facts": f,
            }
        )

    issues = [x for x in sites if x["cause"] != "healthy"]
    safety = [x for x in issues if x["cause"] == "safety"]
    money = [x for x in issues if x["cause"] != "safety"]
    stake_total = float(sum(x["stake"] for x in issues))
    risk = min(issues, key=lambda x: x["renewal_days"]) if issues else None
    ship = g21[g21["passes"]]
    n_ship, n_sites = len(ship), len(sites)

    if safety:
        parts = [
            f"Safety first: {early_4w} cleans ended early in the last four weeks at {_join([x['name'] for x in safety])}. "
            f"Moving {_join([x['facts']['product'] for x in safety])} to the timer recipe today is the top decision."
        ]
    elif early_4w == 0:
        parts = ["Cleaning stayed safe: no cleans ended early in the last four weeks."]
    else:
        parts = [f"{early_4w} cleans ended early in the last four weeks."]
    if money:
        n = len(money)
        parts.append(
            f"Savings are at {share:.0%} of target because of {WORDS.get(n, n)} fixable issue{'s' if n != 1 else ''} "
            f"worth {usd(stake_total)} a week: {_join([ISSUE[x['cause']].format(x['name']) for x in money])}."
        )
    elif not safety:
        parts.append(f"All {WORDS.get(n_sites, n_sites)} sites are on track, at {share:.0%} of target.")
    else:
        parts.append(f"Savings are at {share:.0%} of target.")
    if risk:
        parts.append(
            f"The biggest renewal risk is {risk['name']}, which renews {fdate(risk['renewal_date'])} "
            + (f"with savings at {risk['share7']} of target last week." if risk["cause"] != "safety" else "with an open safety issue.")
        )
    held = [f"{p} stays on the timer at {C.SITES[s]['name']}" for s, lst in zip(g21.index, g21["new_products"], strict=False) for p in lst]
    held_txt = f"; {_join(held)} until it has its own data" if held else ""
    if n_ship == n_sites:
        parts.append(
            f"The updated model, v2.1, passed every check at all {WORDS.get(n_ship, n_ship)} sites and is ready for a "
            f"two-week trial on one line at each{held_txt}."
        )
    elif n_ship:
        parts.append(f"The updated model, v2.1, passed every check at {n_ship} of {n_sites} sites.")
    else:
        parts.append("The updated model, v2.1, has not passed the checks yet.")

    decisions = [
        f"Today: move {x['facts']['product']} at {x['name']} to the timer recipe and take a validation swab on the "
        f"next {x['facts']['product']} clean."
        for x in safety
    ]
    decisions += [
        f"Make sure a field engineer cleans {x['name']}'s sensor window at the {x['facts']['shutdown']} shutdown. "
        f"{x['name']} renews {fdate(x['renewal_date'])} and was at {x['share7']} of target last week."
        for x in issues
        if x["cause"] == "sensor"
    ]
    if n_ship:
        top = ship["diff_week"].idxmax()
        where = f"all {WORDS.get(n_ship, n_ship)} sites" if n_ship == n_sites else f"{n_ship} of {n_sites} sites"
        decisions.append(
            f"Approve a two-week v2.1 trial on one line at each site, starting with {C.SITES[top]['name']}, where it "
            f"adds {usd(ship.loc[top, 'diff_week'])} a week. It passed the safety and savings checks at {where}, and it "
            "reaches every line only after a clean trial, with automatic rollback."
        )
    decisions += [
        f"Have the account team raise the {'pump' if x['cause'] == 'plant' else 'caustic heater'} with {x['name']}'s "
        f"plant manager. It's their equipment, and fixing it is worth {x['worth']} a week."
        for x in issues
        if x["cause"] in ("plant", "heating")
    ]

    kpis = [
        {"label": "Simulated savings, last 4 weeks", "value": usd(saved), "sub": f"{share:.0%} of target"},
        {"label": "Cleans ended early, last 4 weeks", "value": str(early_4w), "sub": f"out of {steps_4w:,} cleaning steps"},
        {"label": "Savings to recover per week", "value": usd(stake_total), "sub": f"{len(issues)} of {n_sites} sites need action"},
        {
            "label": "Biggest renewal risk",
            "value": risk["name"] if risk else "None",
            "sub": f"renews {fdate(risk['renewal_date'])}, in {risk['renewal_days']} days" if risk else "all sites on track",
        },
    ]
    facts = {
        "Week ending": date_y(as_of),
        "Savings, last 4 weeks": usd(saved),
        "Share of target, last 4 weeks": f"{share:.0%}",
        "Cleans ended early, last 4 weeks": str(early_4w),
        "Sites needing action": f"{len(issues)} of {n_sites}",
        "Savings to recover per week": usd(stake_total),
        "Updated model v2.1": f"passed the safety and savings checks at {n_ship} of {n_sites} sites",
    }
    for x in sites:
        facts[f"{x['name']} ({x['industry']})"] = f"{x['status']}. {x['going']} Next: {x['doing']} Renews {x['renewal']}."
    return {
        "as_of": as_of,
        "bridge": fleet_bridge(analysis),
        "summary": " ".join(parts),
        "facts": facts,
        "kpis": kpis,
        "sites": sites,
        "decisions": decisions,
        "costs": analysis["costs"],
        "saved": saved,
        "share": share,
        "stake_total": stake_total,
    }


def ai_summary(brief: dict, api_key: str, model: str | None = None) -> str:
    return call_claude(EXEC_SYSTEM, f"Summary:\n\n{brief['summary']}\n\nRewrite it.", api_key, model, max_tokens=400)
