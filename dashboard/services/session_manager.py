"""Manage shared Streamlit application state."""

import streamlit as st

from dashboard.services.runtime_context import RuntimeContext

from src.governance.access_policy import (
    get_viewer as get_viewer_by_id,
    list_viewers,
)


def initialize_session() -> None:
    """Initialize application state once per browser session."""

    defaults = {
        "active_context": None,
        "active_report": None,
        "pipeline_result": None,
    }

    for key, value in defaults.items():

        if key not in st.session_state:

            st.session_state[key] = value


def activate_context(
    context: RuntimeContext,
    report: dict,
) -> None:
    """Activate a validated pipeline execution."""

    if report.get("status") != "SUCCESS":

        raise ValueError(
            "Cannot activate an unsuccessful pipeline."
        )

    if (
        report["versions"]["feature_release_id"]
        != context.feature_release_id
    ):

        raise ValueError(
            "Report and runtime context do not match."
        )

    st.session_state["active_context"] = context

    st.session_state["active_report"] = report


def get_active_context() -> RuntimeContext | None:
    """Return the currently selected runtime context."""

    return st.session_state.get("active_context")


def get_active_report() -> dict | None:
    """Return the currently selected pipeline report."""

    return st.session_state.get("active_report")


VIEWER_KEY = "viewer_id"


def get_viewer():
    """Who is looking at the dashboard right now (demo identity)."""

    viewers = list_viewers()

    user_id = st.session_state.get(VIEWER_KEY, viewers[0].user_id)

    try:
        return get_viewer_by_id(user_id)
    except KeyError:
        # Stale id from an older policy file - fall back to the default.
        return viewers[0]


def clear_active_context() -> None:
    """Clear the selected execution without deleting artifacts."""

    st.session_state["active_context"] = None

    st.session_state["active_report"] = None

    st.session_state["pipeline_result"] = None