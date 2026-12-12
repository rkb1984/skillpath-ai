import streamlit as st

from dashboard.services.session_manager import (
    initialize_session,
    get_active_context,
)

from dashboard.views import pipeline_control
from dashboard.views import data_quality
from dashboard.views import feature_store
from dashboard.views import learning_planner
from dashboard.views import learning_schedule
from dashboard.views import dynamic_replanning
from dashboard.views import assessment_governance


# --------------------------------------------------
# Application configuration
# --------------------------------------------------

st.set_page_config(
    page_title="SkillPath AI",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)

initialize_session()


# --------------------------------------------------
# Sidebar navigation
# --------------------------------------------------

st.sidebar.title("SkillPath AI")

st.sidebar.caption(
    "Enterprise Competency & Learning Planning"
)

page = st.sidebar.radio(
    "Navigation",
    [
        "Executive Overview",
        "Pipeline Control Center",
        "Data Quality",
        "Feature Store Explorer",
        "Employee Learning Planner",
        "Learning Schedule",
        "Dynamic Replanning",
        "Assessment & Governance",
    ],
)

st.sidebar.divider()

st.sidebar.subheader("Runtime Context")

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

    st.sidebar.caption("Feature release")

    st.sidebar.code(
        context.feature_release_id[:20]
        + "..."
    )

    st.sidebar.caption("Decision cutoff")

    st.sidebar.write(
        context.decision_cutoff
    )

st.sidebar.caption(
    "BITS Pilani WILP"
)

st.sidebar.caption(
    "AIML ZG509 - Architecting AI Systems"
)

# --------------------------------------------------
# Main application
# --------------------------------------------------

if page == "Executive Overview":

    st.title("SkillPath AI")

    st.subheader(
        "Enterprise Competency & Learning Planning Platform"
    )

    st.info(
        "Architecture demonstration using synthetic enterprise data."
    )

    st.markdown("### Business Use Cases")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.markdown("#### Employee Onboarding")
        st.write(
            "Prepare new employees for their target roles."
        )

    with col2:
        st.markdown("#### Career Progression")
        st.write(
            "Identify competency gaps for internal promotions."
        )

    with col3:
        st.markdown("#### Technology Transition")
        st.write(
            "Prepare employees for new technologies and PoC assignments."
        )

    st.divider()

    st.markdown("### System Capabilities")

    st.write(
        """
        - Governed multi-source data ingestion
        - Data quality validation
        - Unified feature store
        - Personalized learning recommendations
        - Finite-capacity learning scheduling
        - Event-driven dynamic replanning
        - Assessment and human approval
        """
    )

elif page == "Pipeline Control Center":

    pipeline_control.render()

elif page == "Data Quality":

    data_quality.render()

elif page == "Feature Store Explorer":

    feature_store.render()

elif page == "Employee Learning Planner":

    learning_planner.render()

elif page == "Learning Schedule":

    learning_schedule.render()

elif page == "Dynamic Replanning":

    dynamic_replanning.render()

elif page == "Assessment & Governance":

    assessment_governance.render()

else:

    st.title(page)

    st.info(
        "This component will be implemented "
        "in a subsequent development session."
    )