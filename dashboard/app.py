"""SkillPath AI Streamlit application entrypoint."""

# Make the repository root available to Python in cloud deployments.
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
    
import streamlit as st

from dashboard.services.session_manager import (
    VIEWER_KEY,
    initialize_session,
    get_active_context,
    get_viewer,
    log_preview,
    sign_in,
    sign_out,
    signed_in_upstream,
    signed_in_user,
)

from src.governance.access_policy import (
    allowed_pages,
    list_viewers,
    preview_options,
)

from dashboard.page_registry import (
    get_page_names,
    render_page,
)

from dashboard.components.common_ui import (
    compact_identifier,
)


st.set_page_config(
    page_title="SkillPath AI",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)

initialize_session()


def render_sign_in():
    """Sign-in page. Nothing else renders until someone signs in."""

    st.title("SkillPath AI")

    st.caption(
        "Sign in to continue. What you can open depends on your role."
    )

    with st.form("sign_in"):
        user_id = st.text_input("User ID")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")

    if submitted:
        result = sign_in(user_id, password)

        if result.ok:
            st.rerun()
        elif result.reason == "account locked":
            st.error("Too many failed attempts. Try again in a few minutes.")
        else:
            # Same message either way, so the form doesn't reveal which
            # user ids exist.
            st.error("Invalid user ID or password.")

    with st.expander("Demo accounts"):
        st.caption(
            "Synthetic users for the demo. The shared password is "
            "auth.demo_password in config/privacy_policy.yaml."
        )
        st.table([
            {"User ID": viewer.user_id, "Who": viewer.label, "Role": viewer.role}
            for viewer in list_viewers()
        ])


actor = signed_in_user()

if actor is None:
    render_sign_in()
    st.stop()


# Sidebar navigation

st.sidebar.title("SkillPath AI")

st.sidebar.caption(
    "Enterprise Competency & Learning Planning"
)

st.sidebar.markdown(f"**Signed in:** {actor.label}")

if signed_in_upstream():
    st.sidebar.caption("Signed in by the host (SKILLPATH_AUTH_USER).")
elif st.sidebar.button("Sign out"):
    sign_out()
    st.rerun()

# "Viewing as" previews someone with narrower access (see can_preview_as),
# e.g. an L&D partner checking what a manager or SME would see.
choices = {actor.user_id: actor}
choices.update({v.user_id: v for v in preview_options(actor)})

if st.session_state.get(VIEWER_KEY) not in choices:
    st.session_state[VIEWER_KEY] = actor.user_id

if len(choices) > 1:
    st.sidebar.selectbox(
        "Viewing as",
        options=list(choices),
        format_func=lambda user_id: (
            "Myself" if user_id == actor.user_id else choices[user_id].label
        ),
        key=VIEWER_KEY,
        help=(
            "Preview what someone with narrower access sees. "
            "Every switch is written to the access log."
        ),
    )

viewer = get_viewer()

log_preview(actor, viewer)

st.sidebar.caption(
    f"Role: {viewer.role} · Scope: "
    + ("all employees" if viewer.employees is None
       else ", ".join(sorted(viewer.employees)))
)

page = st.sidebar.radio(
    "Navigation",
    allowed_pages(viewer, get_page_names()),
)

st.sidebar.divider()

st.sidebar.subheader(
    "Runtime Context"
)

context = get_active_context()

if context is None:

    st.sidebar.warning(
        "No active pipeline execution."
    )

else:

    st.sidebar.success(
        "Runtime context active."
    )

    st.sidebar.caption("Execution")

    st.sidebar.write(
        context.run_directory.name
    )

    st.sidebar.caption(
        "Feature release"
    )

    st.sidebar.code(
        compact_identifier(
            context.feature_release_id
        )
    )

    st.sidebar.caption(
        "Decision cutoff"
    )

    st.sidebar.write(
        context.decision_cutoff
    )

st.sidebar.caption(
    "BITS Pilani WILP"
)

st.sidebar.caption(
    "AIML ZG509 - Architecting AI Systems"
)


# Dispatch to the registered page renderer.

render_page(page)