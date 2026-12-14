"""Manage shared Streamlit application state."""

import os

import streamlit as st

from dashboard.services.runtime_context import RuntimeContext

from src.governance.access_policy import (
    Decision,
    as_preview,
    can_preview_as,
    get_viewer as get_viewer_by_id,
    record_access,
)
from src.governance.identity import authenticate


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


AUTH_KEY = "auth_user"
VIEWER_KEY = "viewer_id"

# Identity already checked upstream (an SSO proxy, or a headless test run).
# Leave it unset on any shared deployment, or everyone becomes that user.
TRUSTED_USER_ENV = "SKILLPATH_AUTH_USER"

# Per-session flags that must not outlive the person who set them.
_PERSONAL_KEYS = (AUTH_KEY, VIEWER_KEY, "_access_audited", "_preview_logged")


def signed_in_user():
    """The person who actually signed in, or None."""

    user_id = (
        st.session_state.get(AUTH_KEY)
        or os.environ.get(TRUSTED_USER_ENV)
    )

    if not user_id:
        return None

    try:
        return get_viewer_by_id(user_id)
    except KeyError:
        # The user was removed from the policy file since signing in.
        st.session_state.pop(AUTH_KEY, None)
        return None


def signed_in_upstream():
    return AUTH_KEY not in st.session_state and bool(
        os.environ.get(TRUSTED_USER_ENV)
    )


def sign_in(user_id, password):
    result = authenticate(user_id, password)
    user_id = (user_id or "").strip()

    try:
        viewer = get_viewer_by_id(user_id)
    except KeyError:
        viewer = None

    # Log the attempt, but never echo back an unknown id: people sometimes
    # type their password into the user field.
    record_access(
        viewer if result.ok or viewer else None,
        "sign_in",
        "dashboard",
        Decision(result.ok, result.reason),
        note=None if viewer else "unrecognised user id",
    )

    if result.ok:
        for key in _PERSONAL_KEYS:
            st.session_state.pop(key, None)
        st.session_state[AUTH_KEY] = viewer.user_id

    return result


def sign_out():
    actor = signed_in_user()

    if actor is not None:
        record_access(
            actor, "sign_out", "dashboard", Decision(True, "signed out")
        )

    for key in _PERSONAL_KEYS:
        st.session_state.pop(key, None)


def get_viewer():
    """Whose access the dashboard shows right now.

    Normally the signed-in user. With "Viewing as" it's someone with
    narrower access, tagged with who is previewing so the log stays honest.
    """

    actor = signed_in_user()

    if actor is None:
        return None

    target_id = st.session_state.get(VIEWER_KEY, actor.user_id)

    if target_id == actor.user_id:
        return actor

    try:
        target = get_viewer_by_id(target_id)
    except KeyError:
        return actor

    if not can_preview_as(actor, target):
        return actor

    return as_preview(actor, target)


def log_preview(actor, viewer):
    """Write one audit line each time a preview starts."""

    current = viewer.user_id if viewer.preview_by else None

    if st.session_state.get("_preview_logged") == current:
        return

    st.session_state["_preview_logged"] = current

    if current:
        record_access(
            actor,
            "view_as",
            current,
            Decision(True, "preview of narrower access"),
        )


def clear_active_context() -> None:
    """Clear the selected execution without deleting artifacts."""

    st.session_state["active_context"] = None

    st.session_state["active_report"] = None

    st.session_state["pipeline_result"] = None