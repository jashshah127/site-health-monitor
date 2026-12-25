"""Plant manager note: templates own the substance, the AI only rewrites for readability.

Safety events, savings and deployment decisions come from deterministic templates built on facts the
pipeline computed. The AI may rewrite a template so it reads naturally, and its draft is checked:
  numbers     every number must appear in the computed facts
  complete    every number in the template must still be there
  no absolutes  no "guarantee", "always", "never" and the like
A draft that fails any check is rejected and the template is shown instead.
"""

from __future__ import annotations

import re

from .llm import call_claude

FACT_LABELS = {
    "site": "Site",
    "week_ending": "Week ending",
    "savings": "CIP savings last week",
    "share": "Share of business case",
    "replay_weeks": "Weeks in the upgrade replay",
    "zero": "Sensor zero reading",
    "alert_date": "Alert date",
    "shutdown": "Next shutdown",
    "restore": "Savings restored by the fix, per week",
    "interim": "Extra savings with v2.1, per week",
    "product": "New product",
    "launch": "Launch date",
    "early_k": "Early calls before the fix",
    "early_n": "Steps on the old rule",
    "mitigation": "Moved to the timer recipe",
    "gate_early": "Early calls by v2.1 in the replay",
    "gain_week": "Extra savings with v2.1, per week",
    "flow_down": "CIP flow drop",
    "slower": "Washout slowdown",
    "worst_phase": "Slowest step",
    "worst_min": "Minutes it needed",
    "timer_min": "Timer for that step, minutes",
    "temp": "Caustic temperature",
    "setpoint": "Caustic setpoint",
    "others": "Other products",
    "v21": "Updated model",
}

TEMPLATES = {
    "safety": (
        "Hi team,\n\n"
        "Our monitoring found that since {product} launched on {launch}, {early_k} of its {early_n} cleaning steps were called "
        "finished before the line was fully clean. Please move {product} to your timer recipe today, and take a validation swab "
        "on the next {product} clean.\n\n"
        "{others}: the sensor and the CIP loop read normally. {v21}\n\n"
        "We'll review the swab results with you as soon as they're in, and confirm what the sensor sees in {product} that makes "
        "it read low.\n\n"
        "Laminar Technical Customer Success"
    ),
    "heating": (
        "Hi team,\n\n"
        "CIP savings at {site} came in at {savings} for the week ending {week_ending}, {share} of the business case. "
        "The cleaning model is working as designed. Your caustic wash has averaged {temp} against a {setpoint} setpoint, so the "
        "caustic step needs {slower} longer to wash out, while flow and the sensor read normally.\n\n"
        "We recommend a maintenance check on the caustic heater and its temperature control. Restoring the setpoint is worth "
        "about {restore} a week, and a colder wash also cleans less effectively.\n\n"
        "We can see the temperature but not the heater itself. If the temperature reads normal after the check, we'll look at "
        "the temperature probe next.\n\n"
        "Laminar Technical Customer Success"
    ),
    "sensor": (
        "Hi team,\n\n"
        "CIP savings at {site} came in at {savings} for the week ending {week_ending}, {share} of the business case. "
        "The cleaning model is working as designed; the inline sensor is the cause. Its zero reading has crept up to {zero}, "
        "which makes the line look dirtier than it is, so rinses run longer than they need to. Every clean stayed on the "
        "safe side.\n\n"
        "We recommend cleaning the sensor window at the {shutdown} shutdown, which should restore about {restore} a week. "
        "Our updated model, v2.1, corrects for this kind of drift on its own: over the last {replay_weeks} weeks it would "
        "have saved {interim} a week more, and we'd like to start it on one line after the shutdown.\n\n"
        "We'll confirm the cause when the line is opened. If fresh water still reads above zero after the cleaning, we'll "
        "check the sensor itself.\n\n"
        "Laminar Technical Customer Success"
    ),
    "inputs": (
        "Hi team,\n\n"
        "Since {product} launched on {launch}, our inline sensor has read it differently from your other products, and the "
        "old rule called {early_k} of {early_n} of its cleaning steps finished too early. We moved {product} to your timer "
        "recipe on {mitigation}, and every clean since has stayed on the safe side.\n\n"
        "Our updated model, v2.1, was trained on your {product} runs. Over the last {replay_weeks} weeks of your data it made "
        "{gate_early} early calls and would have saved {gain_week} a week more. We'd like to start it on one line, with "
        "automatic rollback.\n\n"
        "v2.1 has only a few weeks of {product} history, so for the first two weeks on that line we'll ask for a "
        "validation swab after each {product} clean before going further.\n\n"
        "Laminar Technical Customer Success"
    ),
    "plant": (
        "Hi team,\n\n"
        "CIP savings at {site} came in at {savings} for the week ending {week_ending}, {share} of the business case. "
        "The cleaning model is working as designed. Flow through the CIP loop is down {flow_down}, so every rinse needs "
        "{slower} longer to wash out, while caustic temperature holds at {temp} and the sensor reads normally.\n\n"
        "The pattern points to the CIP supply pump. We recommend a maintenance check; restoring flow is worth about "
        "{restore} a week. It also protects your timer recipe: your slowest {worst_phase} in the last two weeks needed "
        "{worst_min} of its {timer_min} minutes.\n\n"
        "We can't see the pump directly. If flow is back to normal after the check and rinses are still slow, we'll look "
        "at the supply valves and spray devices next.\n\n"
        "Laminar Technical Customer Success"
    ),
    "healthy": (
        "Hi team,\n\n"
        "A quick update for the week ending {week_ending}: CIP savings at {site} are running at {share} of the business "
        "case, with no early calls and no drift on the sensor, your products or the CIP loop.\n\n"
        "Our updated model, v2.1, passed our upgrade check on your last {replay_weeks} weeks of data and would add about "
        "{gain_week} a week. We'd like to start it on one line, with automatic rollback.\n\n"
        "There's nothing open on our side.\n\n"
        "Laminar Technical Customer Success"
    ),
}

REWRITE_SYSTEM = (
    "You edit short notes from Laminar's Technical Customer Success team to a customer's plant manager. Rewrite the note "
    "so it reads naturally and warmly. Keep every fact, number, recommendation and caveat. Do not add any new claim, cause, "
    "number, date, promise or reassurance, and do not drop anything. Keep 'Hi team,' and the sign-off. No bullet points, "
    "headings or exclamation marks."
)
ABSOLUTES = ("guarantee", "guaranteed", "always", "never", "risk-free", "no risk", "zero risk", "certainly", "definitely")

_NUM = re.compile(r"(?<![A-Za-z0-9.])\d[\d,]*(?:\.\d+)?")


def _norm(tok: str) -> str:
    tok = tok.replace(",", "")
    if "." in tok:
        tok = tok.rstrip("0").rstrip(".")
    return tok or "0"


def numbers_in(text: str) -> list[str]:
    return [_norm(m) for m in _NUM.findall(text)]


def check_numbers(text: str, facts: dict) -> tuple[bool, list[str], int]:
    """(passed, numbers not found in the facts, how many numbers the text used). Model names like v2.1 are ignored."""
    allowed = {n for v in facts.values() for n in numbers_in(str(v))}
    found = numbers_in(text)
    unknown = sorted({n for n in found if n not in allowed})
    return not unknown, unknown, len(found)


def check_note(text: str, facts: dict, reference: str) -> dict:
    """All three checks on a draft: numbers come from the facts, nothing from the template is missing, no absolutes."""
    ok_nums, unknown, n = check_numbers(text, facts)
    missing = sorted(set(numbers_in(reference)) - set(numbers_in(text)))
    absolutes = [w for w in ABSOLUTES if re.search(rf"\b{re.escape(w)}\b", text, re.I)]
    if "100%" in text and "100%" not in reference:
        absolutes.append("100%")
    return {"ok": ok_nums and not missing and not absolutes, "unknown": unknown, "missing": missing, "absolutes": absolutes, "n": n}


def template_note(cause: str, facts: dict) -> str:
    return TEMPLATES[cause].format(**facts)


def ai_note(cause: str, facts: dict, api_key: str, model: str | None = None) -> str:
    return call_claude(REWRITE_SYSTEM, f"Note:\n\n{template_note(cause, facts)}\n\nRewrite it.", api_key, model)
