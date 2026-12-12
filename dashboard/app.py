"""SkillPath AI Streamlit application entrypoint."""

# Make the repository root available to Python in cloud deployments.
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
    
import streamlit as st

from dashboard.services.session_manager import (
    initialize_session,
    get_active_context,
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


# Sidebar navigation

st.sidebar.title("SkillPath AI")

st.sidebar.caption(
    "Enterprise Competency & Learning Planning"
)

page = st.sidebar.radio(
    "Navigation",
    get_page_names(),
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