"""Interactive, release-pinned employee learning planner."""

import json

import pandas as pd
import streamlit as st

from dashboard.services.session_manager import (
    get_active_context,
    get_viewer,
)

from dashboard.services.learning_planner_service import (
    LearningPlannerError,
    execute_backend_preview,
    load_journey_inventory,
    build_gap_records,
    build_module_records,
    build_selection_trace,
    build_prerequisite_graph,
    build_workload_summary,
    verify_recommendation_replay,
)

from dashboard.components.learning_charts import (
    build_competency_chart,
    build_attainment_chart,
    build_prerequisite_chart,
    build_workload_chart,
)

from dashboard.components.learning_metrics import (
    format_hours,
    render_journey_metrics,
    render_attainment_metrics,
    render_recommendation_metrics,
    render_workload_metrics,
)


PREVIEW_KEY = "learning_planner_preview"

IDENTITY_KEY = "learning_planner_identity"

REPLAY_KEY = "learning_planner_replay"


def context_identity(
    context,
    journey_id,
    backend,
):

    return (
        str(context.run_directory),
        context.feature_release_id,
        journey_id,
        backend,
    )


def synchronize_preview(identity):

    """Invalidate the preview if its context changes."""

    if st.session_state.get(
        IDENTITY_KEY
    ) != identity:

        st.session_state.pop(
            PREVIEW_KEY,
            None,
        )

        st.session_state.pop(
            REPLAY_KEY,
            None,
        )

        st.session_state[
            IDENTITY_KEY
        ] = identity

def render_journey_selector(context):

    viewer = get_viewer()

    # Employees only see their own journey, managers only their team's.
    inventory = [
        row for row in load_journey_inventory(context)
        if viewer.covers(row["employee_id"])
    ]

    if not inventory:

        st.info(
            "No published journeys are available."
        )

        return None

    index = {
        row["journey_id"]: row
        for row in inventory
    }

    def journey_label(journey_id):

        row = index[journey_id]

        return (
            f'{journey_id} | '
            f'{row["employee_id"]} | '
            f'{row["journey_type"] or "Ineligible"} | '
            f'{row["planning_status"]}'
        )

    columns = st.columns([3, 1])

    journey_id = columns[0].selectbox(
        "Employee Journey",
        options=list(index),
        format_func=journey_label,
        key="learning_planner_journey",
    )

    backend = columns[1].selectbox(
        "Feature Backend",
        options=["online", "offline"],
        key="learning_planner_backend",
    )

    selected = index[journey_id]

    identity = context_identity(
        context,
        journey_id,
        backend,
    )

    synchronize_preview(identity)

    if selected["planning_status"] == "BLOCKED":

        st.warning(
            "This journey is blocked by "
            "planning governance controls."
        )

        st.write(
            "Reason codes:",
            ", ".join(
                selected["reason_codes"]
            ),
        )

    if st.button(
        "Generate Recommendation Preview",
        type="primary",
        key="learning_generate_preview",
    ):

        st.session_state.pop(
            PREVIEW_KEY,
            None,
        )

        st.session_state.pop(
            REPLAY_KEY,
            None,
        )

        try:

            with st.spinner(
                "Executing the governed "
                "learning recommendation engine..."
            ):

                preview = execute_backend_preview(
                    context,
                    journey_id,
                    backend=backend,
                )

            st.session_state[
                PREVIEW_KEY
            ] = preview

        except (
            LearningPlannerError,
            OSError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:

            st.error(
                f"Unable to generate preview: {exc}"
            )

    st.caption(
        "This operation generates a read-only "
        "recommendation preview. It does not "
        "create or approve an operational plan."
    )

    return selected

def render_journey_overview(preview):

    planning = preview["planning_input"]

    rows = planning["rows"]

    journey = rows["journey_contexts"][0]

    summary = rows["target_summaries"][0]

    st.subheader(
        "Employee Development Context"
    )

    columns = st.columns(3)

    columns[0].write(
        f'**Employee:** {journey["employee_id"]}'
    )

    columns[0].write(
        f'**Journey:** {journey["journey_id"]}'
    )

    columns[1].write(
        f'**Current Role:** '
        f'{journey["current_role_id"]}'
    )

    columns[1].write(
        f'**Target Role:** '
        f'{journey["target_role_id"]}'
    )

    columns[2].write(
        f'**Start Date:** {journey["start_date"]}'
    )

    columns[2].write(
        f'**Target Date:** {journey["target_date"]}'
    )

    st.divider()

    render_journey_metrics(summary)

    st.subheader(
        "Evidence and Attainment"
    )

    render_attainment_metrics(summary)

    st.plotly_chart(
        build_attainment_chart(summary),
        width="stretch",
        key="learning_attainment_chart",
    )

    st.caption(
        "Attainment bounds describe the effect "
        "of missing competency evidence. "
        "They are not statistical confidence "
        "intervals or predicted learning outcomes."
    )

    if summary[
        "complete_evidence_attainment"
    ] is None:

        st.warning(
            "Complete-evidence attainment cannot "
            "be established because one or more "
            "required competencies remain unknown."
        )

    st.subheader(
        "Role Requirement Transitions"
    )

    transitions = [
        {
            "Transition": key.replace("_", " ").title(),
            "Skill Count": value,
        }

        for key, value in journey[
            "transition_counts"
        ].items()
    ]

    st.dataframe(
        pd.DataFrame(transitions),
        width="stretch",
        hide_index=True,
    )

    if journey["poc_brief_lineage"]:

        with st.expander(
            "PoC Requirement Source Lineage"
        ):

            st.json(
                journey["poc_brief_lineage"]
            )

    with st.expander(
        "Complete Governed Journey Context"
    ):

        st.json(journey)

def render_gap_analysis(preview):

    st.subheader(
        "Required Competencies"
    )

    records = build_gap_records(
        preview
    )

    if not records:

        st.info(
            "No required competency records."
        )

        return

    actions = st.multiselect(
        "Development Action",
        options=[
            "DEVELOP",
            "ASSESS",
            "NO_GAP",
        ],
        default=[
            "DEVELOP",
            "ASSESS",
            "NO_GAP",
        ],
        key="learning_gap_filter",
    )

    filtered = [
        row for row in records
        if row["development_action"] in actions
    ]

    if not filtered:

        st.info(
            "No competencies match the filter."
        )

        return

    st.plotly_chart(
        build_competency_chart(filtered),
        width="stretch",
        key="learning_competency_chart",
    )

    st.caption(
        "Missing proficiency is unknown, "
        "not zero. An assessment marker is "
        "displayed at the target level solely "
        "to identify the unknown requirement."
    )

    display = pd.DataFrame(filtered)

    display = display.rename(
        columns={
            "skill_id": "Skill ID",
            "skill_name": "Skill",
            "current_proficiency": "Current",
            "target_proficiency": "Target",
            "gap": "Gap",
            "attainment": "Attainment",
            "importance_weight": "Importance",
            "weighted_shortfall": "Weighted Shortfall",
            "status": "Status",
            "development_action": "Action",
        }
    )

    st.dataframe(
        display,
        width="stretch",
        hide_index=True,
        column_config={
            "Current":
                st.column_config.NumberColumn(
                    format="%.2f"
                ),

            "Gap":
                st.column_config.NumberColumn(
                    format="%.2f"
                ),

            "Weighted Shortfall":
                st.column_config.NumberColumn(
                    format="%.3f"
                ),
        },
    )

    st.subheader(
        "Competency Evidence"
    )

    selected_skill = st.selectbox(
        "Inspect Skill Evidence",
        options=[
            row["skill_id"]
            for row in filtered
        ],
        format_func=lambda skill_id: next(
            row["skill_name"]
            for row in filtered
            if row["skill_id"] == skill_id
        ),
        key="learning_evidence_skill",
    )

    targets = preview[
        "planning_input"
    ]["rows"]["targets"]

    selected_target = next(
        row for row in targets
        if row["skill_id"] == selected_skill
    )

    if selected_target["proficiency"] is None:

        st.warning(
            "No contributing proficiency evidence "
            "is available for this skill."
        )

    else:

        st.write(
            "**Published proficiency:**",
            selected_target["proficiency"],
        )

        st.write(
            "**Evidence identifiers:**",
            selected_target["evidence_ids"],
        )

        if selected_target[
            "evidence_lineage"
        ]:

            st.dataframe(
                pd.DataFrame(
                    selected_target["evidence_lineage"]
                ),
                width="stretch",
                hide_index=True,
            )

    with st.expander(
        "Target Requirement Lineage"
    ):

        st.json(
            {
                "formal_lineage":
                    selected_target["formal_lineage"],

                "additional_lineage":
                    selected_target["additional_lineage"],
            }
        )

def render_learning_recommendations(preview):

    decision = preview[
        "recommendation"
    ]["decision"]

    st.subheader(
        "Recommended Learning Intervention"
    )

    render_recommendation_metrics(
        decision
    )

    st.caption(
        "Development coverage measures whether "
        "selected modules address known gaps. "
        "It does not establish that the employee "
        "has completed training or attained proficiency."
    )

    records = build_module_records(
        preview
    )

    if records:

        st.dataframe(
            pd.DataFrame(records),
            width="stretch",
            hide_index=True,
        )

        modules = {
            row["module_id"]: row
            for row in records
        }

        selected = st.selectbox(
            "Inspect Recommended Module",
            options=list(modules),
            format_func=lambda mid: (
                f'{mid} — '
                f'{modules[mid]["module_name"]}'
            ),
            key="learning_selected_module",
        )

        module = modules[selected]

        columns = st.columns(3)

        columns[0].metric(
            "Learning Duration",
            format_hours(
                module["duration_hours"]
            ),
        )

        columns[1].metric(
            "Direct Prerequisites",
            len(
                module["direct_prerequisite_ids"]
            ),
        )

        columns[2].metric(
            "Covered Development Skills",
            len(
                module["covered_skill_ids"]
            ),
        )

        st.write(
            "**Selected as greedy root:**",
            module["selected_as_root"],
        )

        st.write(
            "**Required by modules:**",
            module["required_by_module_ids"],
        )

        st.write(
            "**Covered development skills:**",
            module["covered_skill_ids"],
        )

        evaluation = preview[
            "evaluation"
        ]["evaluation"]

        checkpoint = next(
            row
            for row in evaluation["module_evaluations"]
            if row["module_id"] == selected
        )

        rubric = checkpoint["rubric"]

        with st.expander(
            "Approved Module Evaluation Rubric"
        ):

            st.write(
                "**Rubric ID:**",
                rubric["rubric_id"],
            )

            st.write(
                "**Version:**",
                rubric["rubric_version"],
            )

            st.write(
                "**Practical Task:**",
                rubric["practical_task"],
            )

            st.write(
                "**Reviewer Role:**",
                rubric["reviewer_role"],
            )

            st.metric(
                "Pass Threshold",
                f'{rubric["pass_threshold"]}/100',
            )

            st.dataframe(
                pd.DataFrame(
                    rubric["criteria"]
                ),
                width="stretch",
                hide_index=True,
            )

            st.info(
                "Human sign-off is required. "
                "No actual assessment outcome "
                "has been created by this preview."
            )

    else:

        st.info(
            "No learning modules were selected."
        )

    st.subheader(
        "Independent Diagnostic Assessments"
    )

    assessments = decision[
        "assessment_requests"
    ]

    if assessments:

        display = [
            {
                "Skill":
                    row["skill_name"],

                "Target":
                    row["target_level"],

                "Current":
                    "Unknown",

                "Assessment Duration":
                    "Unknown",

                "Candidate Modules":
                    ", ".join(
                        row["candidate_module_ids"]
                    ),
            }

            for row in assessments
        ]

        st.dataframe(
            pd.DataFrame(display),
            width="stretch",
            hide_index=True,
        )

        st.warning(
            "Candidate training modules do not "
            "replace an approved independent "
            "diagnostic assessment."
        )

    else:

        st.info(
            "No independent assessments required."
        )

    if decision[
        "uncovered_skill_ids"
    ]:

        st.warning(
            "One or more known development "
            "requirements remain uncovered."
        )

        st.json(
            decision["uncovered_requirements"]
        )

def render_prerequisite_explorer(preview):

    graph = build_prerequisite_graph(
        preview
    )

    nodes = graph["nodes"]

    edges = graph["edges"]

    st.subheader(
        "Learning Dependency Network"
    )

    columns = st.columns(4)

    columns[0].metric(
        "Selected Modules",
        len(nodes),
    )

    columns[1].metric(
        "Direct Dependencies",
        len(edges),
    )

    columns[2].metric(
        "Greedy Roots",
        sum(
            node["selected_as_root"]
            for node in nodes
        ),
    )

    columns[3].metric(
        "Maximum Dependency Depth",
        max(
            (
                node["depth"]
                for node in nodes
            ),
            default=0,
        ),
    )

    if nodes:

        st.plotly_chart(
            build_prerequisite_chart(graph),
            width="stretch",
            key="learning_prerequisite_chart",
        )

        st.caption(
            "Arrows point from prerequisite "
            "modules to dependent modules."
        )

        st.caption(
            "Graph depth describes dependency "
            "structure, not scheduled dates."
        )

        st.dataframe(
            pd.DataFrame(nodes),
            width="stretch",
            hide_index=True,
        )

    if edges:

        st.subheader(
            "Direct Dependency Relationships"
        )

        st.dataframe(
            pd.DataFrame(edges).rename(
                columns={
                    "source": "Prerequisite",
                    "target": "Dependent Module",
                }
            ),
            width="stretch",
            hide_index=True,
        )

    else:

        st.info(
            "The selected learning modules "
            "have no direct prerequisite relationships."
        )

    st.info(
        "Planning a dependent learning module "
        "does not authorize progression. "
        "The backend evaluation policy requires "
        "human-signed prerequisite passes."
    )

def render_learning_workload(preview):

    workload = build_workload_summary(
        preview
    )

    st.subheader(
        "Baseline Learning Capacity Analysis"
    )

    render_workload_metrics(workload)

    st.plotly_chart(
        build_workload_chart(workload),
        width="stretch",
        key="learning_workload_chart",
    )

    st.subheader(
        "Learning Workload Composition"
    )

    columns = st.columns(2)

    columns[0].metric(
        "Greedy Root Module Hours",
        format_hours(
            workload["root_module_hours"]
        ),
    )

    columns[1].metric(
        "Non-root Module Hours",
        format_hours(
            workload["non_root_module_hours"]
        ),
    )

    st.caption(
        "Non-root modules can cover development "
        "skills as well as satisfy prerequisites."
    )

    st.subheader(
        "Feature Workload Reconciliation"
    )

    columns = st.columns(3)

    columns[0].metric(
        "Reference Module Workload",
        format_hours(
            workload["reference_workload_hours"]
        ),
    )

    columns[1].metric(
        "Recommendation Workload",
        format_hours(
            workload["learning_hours"]
        ),
    )

    columns[2].metric(
        "Reference Reconciliation",
        (
            "PASS"
            if workload["reference_matches"]
            else "DIFFERENT"
        ),
    )

    st.metric(
        "Schedule Feasibility",
        workload["schedule_feasibility"],
    )

    st.caption(
        "A different reference workload is not "
        "automatically an invalid recommendation. "
        "It requires investigation of the "
        "selection policies and selected modules."
    )

    st.info(
        "Capacity values are taken from the "
        "original pinned feature release. "
        "Post-event capacity overlays are not "
        "included in this recommendation preview."
    )

    with st.expander(
        "Complete Workload Contract"
    ):

        st.json(workload)

def render_decision_explanation(
    context,
    preview,
    backend,
):

    recommendation = preview[
        "recommendation"
    ]

    decision = recommendation["decision"]

    evaluation = preview[
        "evaluation"
    ]["evaluation"]

    st.subheader(
        "Recommendation Policy"
    )

    st.write(
        "**Algorithm:** Deterministic "
        "prerequisite-aware greedy selection"
    )

    st.write(
        "**Policy Version:**",
        decision["policy_version"],
    )

    st.latex(
        r"R_m = "
        r"\frac{"
        r"\text{Incremental module hours}"
        r"}{"
        r"\text{Newly covered development skills}"
        r"}"
    )

    st.caption(
        "Candidates are ordered by hours per "
        "newly covered skill, incremental hours "
        "and module ID. This is a heuristic, "
        "not a global optimality guarantee."
    )

    st.subheader(
        "Actual Greedy Selection Trace"
    )

    trace = build_selection_trace(
        preview
    )

    if trace:

        st.dataframe(
            pd.DataFrame(trace),
            width="stretch",
            hide_index=True,
        )

        for step in trace:

            title = (
                f'Iteration {step["iteration"]} — '
                f'{step["root_module_id"]}'
            )

            with st.expander(title):

                st.write(
                    "**Additional modules:**",
                    step["added_module_ids"],
                )

                st.write(
                    "**Newly covered skills:**",
                    step["newly_covered_skill_ids"],
                )

                st.metric(
                    "Incremental Hours",
                    format_hours(
                        step["incremental_hours"]
                    ),
                )

                st.metric(
                    "Hours per New Skill",
                    f'{step["hours_per_new_skill"]:.2f}',
                )

    else:

        st.info(
            "No greedy selection iterations "
            "were required."
        )

    st.subheader(
        "Evaluation and Assessment Restrictions"
    )

    st.write(
        "**Duration Policy:**",
        evaluation["duration_policy"],
    )

    st.write(
        "**Prerequisite Policy:**",
        evaluation["prerequisite_policy"],
    )

    st.write(
        "**Timing Status:**",
        evaluation["timing_status"],
    )

    st.subheader(
        "Decision Provenance"
    )

    st.json(
        {
            "feature_release_id":
                recommendation["feature_release_id"],

            "decision_cutoff":
                recommendation["decision_cutoff"],

            "selection_mode":
                recommendation["selection_mode"],

            "decision_sha256":
                recommendation["decision_sha256"],

            "fingerprints":
                preview["fingerprints"],
        }
    )

    st.subheader(
        "Deterministic Replay Verification"
    )

    st.caption(
        "The replay verification service executes "
        "two online-store recommendation previews "
        "and compares their complete responses."
    )

    if st.button(
        "Verify Deterministic Replay",
        key="learning_verify_replay",
    ):

        st.session_state.pop(
            REPLAY_KEY,
            None,
        )

        try:

            with st.spinner(
                "Verifying recommendation reproducibility..."
            ):

                result = verify_recommendation_replay(
                    context,
                    decision["journey_id"],
                )

            st.session_state[
                REPLAY_KEY
            ] = result

        except (
            LearningPlannerError,
            OSError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:

            st.error(
                f"Replay verification failed: {exc}"
            )

    result = st.session_state.get(
        REPLAY_KEY
    )

    if result:

        columns = st.columns(3)

        columns[0].metric(
            "Deterministic Replay",
            (
                "PASS"
                if result["identical_replay"]
                else "FAIL"
            ),
        )

        columns[1].metric(
            "Operational Database Unchanged",
            (
                "PASS"
                if result["operational_database_unchanged"]
                else "FAIL"
            ),
        )

        columns[2].metric(
            "Replay Decision Matches Preview",
            (
                "PASS"
                if result["decision_fingerprint"]
                == recommendation["decision_sha256"]
                else "FAIL"
            ),
        )

        with st.expander(
            "Replay Verification Evidence"
        ):

            st.json(result)

    st.download_button(
        "Download Recommendation and Evaluation JSON",
        data=json.dumps(
            preview,
            indent=2,
            allow_nan=False,
        ),
        file_name=(
            f'{decision["journey_id"]}'
            f'_{backend}_learning_preview.json'
        ),
        mime="application/json",
        key="learning_download_preview",
    )

def render():

    st.title(
        "Employee Learning Planner"
    )

    st.caption(
        "Evidence-based competency analysis, "
        "prerequisite-aware learning recommendations "
        "and governed evaluation planning."
    )

    context = get_active_context()

    if context is None:

        for key in (
            PREVIEW_KEY,
            IDENTITY_KEY,
            REPLAY_KEY,
        ):

            st.session_state.pop(
                key,
                None,
            )

        st.info(
            "Run or load a successful pipeline "
            "execution in the Pipeline Control Center."
        )

        return

    st.caption(
        f"Active feature release: "
        f"{context.feature_release_id}"
    )

    try:

        selected = render_journey_selector(
            context
        )

        if selected is None:

            return

        preview = st.session_state.get(
            PREVIEW_KEY
        )

        if preview is None:

            st.info(
                "Select a journey and generate "
                "a recommendation preview."
            )

            return

        planning = preview["planning_input"]

        status = planning["status"]

        st.metric(
            "Planning Response",
            status,
        )

        if status == "BLOCKED":

            st.warning(
                "The backend rejected this journey "
                "under its governance controls. "
                "No learning recommendations or "
                "evaluation activities were created."
            )

            with st.expander(
                "Backend Eligibility Response"
            ):

                st.json(
                    {
                        "journey_id":
                            planning["journey_id"],

                        "status":
                            status,

                        "planning_rows":
                            planning["rows"],
                    }
                )

            return

        if status == "NOT_FOUND":

            st.warning(
                "The requested journey does not exist."
            )

            return

        st.success(
            "Verified recommendation preview generated."
        )

        tabs = st.tabs(
            [
                "Journey Overview",
                "Competency Gap Analysis",
                "Learning Recommendations",
                "Prerequisite Explorer",
                "Learning Workload",
                "Decision Explanation",
            ]
        )

        with tabs[0]:

            render_journey_overview(
                preview
            )

        with tabs[1]:

            render_gap_analysis(
                preview
            )

        with tabs[2]:

            render_learning_recommendations(
                preview
            )

        with tabs[3]:

            render_prerequisite_explorer(
                preview
            )

        with tabs[4]:

            render_learning_workload(
                preview
            )

        with tabs[5]:

            render_decision_explanation(
                context,
                preview,
                st.session_state[
                    "learning_planner_backend"
                ],
            )

    except (
        LearningPlannerError,
        OSError,
        KeyError,
        TypeError,
        ValueError,
    ) as exc:

        st.error(
            f"Learning Planner unavailable: {exc}"
        )


