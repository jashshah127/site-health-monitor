"""Plant view: zoom from the fleet into a site, into its sensor, down to one cleaning cycle, in one interactive scene."""

from __future__ import annotations

import streamlit as st

from .. import state
from ..components import heading
from ..scene import build_scene, scene_html
from ..state import Costs, Ctx, Scenario

HEIGHT = 660


@st.cache_data(show_spinner=False)
def scene_for(costs: Costs, scenario: Scenario, site: str) -> str:
    """Built once per set of assumptions, fault and selected site; reruns reuse it."""
    return scene_html(build_scene(state.analysis_for(costs, scenario), state.fleet_for(scenario), site))


def render(ctx: Ctx) -> None:
    # This page only: a little less side padding, so the scene gets the width
    st.markdown(
        "<style>.block-container { padding-left: 1.5rem !important; padding-right: 1.5rem !important; }</style>",
        unsafe_allow_html=True,
    )
    st.markdown(
        heading(
            "Plant view",
            "From the fleet to one cleaning step. Pinch out on the trackpad over a site to zoom into it, then its sensor, "
            "then one cleaning cycle; pinch in to go back up. Clicking works too, and Play runs it on its own. "
            "Every layer is drawn from the same simulated data as the rest of the app.",
        ),
        unsafe_allow_html=True,
    )
    # The HTML is generated here from our own data; nothing in it comes from a user
    st.iframe(scene_for(ctx.costs, ctx.scenario, ctx.site), height=HEIGHT)
