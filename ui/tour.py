"""Guided tour: Back and Next walk the five-minute story, switching pages and setting the site for you."""

from __future__ import annotations

import streamlit as st

STEPS = [
    {"page": "exec", "title": "Where the fleet stands", "line": "Safety first, then savings against target and where the money went."},
    {
        "page": "site",
        "site": "B",
        "title": "Site B: what broke",
        "line": "The diagnosis, what's been ruled out, and one cleaning cycle in detail.",
    },
    {
        "page": "handover",
        "site": "B",
        "title": "Site B: taking over the site",
        "line": "The process, the signals and their historian tags, the validation record, and what to ask the plant engineer.",
    },
    {
        "page": "site",
        "site": "B",
        "title": "Site B: the way back to the renewal",
        "line": "A dated plan with owners, and the renewal pack for Feb 5.",
    },
    {
        "page": "site",
        "site": "C",
        "title": "Site C: a product the model didn't know",
        "line": "Early calls on a new product, caught the day it launched.",
    },
    {
        "page": "gate",
        "cand": "v2.0",
        "title": "Proving an upgrade before it ships",
        "line": "v2.0 and its guard, then v2.1 across all four sites.",
    },
    {"page": "fleet", "title": "Every dollar, and where to grow", "line": "The savings ledger, and the circuits still running on timers."},
    {
        "page": "fleet",
        "title": "Your turn",
        "line": "Pick a site and a fault in the sidebar. The monitor isn't told which; it has to find it.",
    },
]


def go(i: int) -> None:
    step = STEPS[i]
    st.session_state["tour"] = i
    if "site" in step:
        st.session_state["site_select"] = step["site"]
    if "cand" in step:
        st.session_state["cand"] = step["cand"]
    st.session_state["goto"] = step["page"]


def start() -> None:
    st.session_state["scenario"] = None  # the tour tells the scripted story
    go(0)


def end() -> None:
    st.session_state["tour"] = None


def controls() -> None:
    """Sidebar controls, always in view while you scroll a page."""
    i = st.session_state.get("tour")
    if i is None:
        st.button("Start the guided tour", on_click=start, width="stretch", key="tour_start")
        return
    st.caption(f"Guided tour, step {i + 1} of {len(STEPS)}")
    back, nxt = st.columns(2)
    back.button("Back", on_click=go, args=(i - 1,), disabled=i == 0, width="stretch", key="tour_back")
    if i < len(STEPS) - 1:
        nxt.button("Next", on_click=go, args=(i + 1,), type="primary", width="stretch", key="tour_next")
    else:
        nxt.button("Finish", on_click=end, type="primary", width="stretch", key="tour_finish")
    st.button("End the tour", on_click=end, width="stretch", key="tour_end")


def banner() -> str:
    """The current step's title, shown above the page so the audience sees what's on screen."""
    i = st.session_state.get("tour")
    if i is None:
        return ""
    step = STEPS[i]
    return (
        f"<div class='tour'><span class='count'>{i + 1} of {len(STEPS)}</span><span class='title'>{step['title']}</span>"
        f"<span class='line'>{step['line']}</span></div>"
    )
