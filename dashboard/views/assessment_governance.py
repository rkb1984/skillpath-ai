"""Assessment inspection and isolated human review workbench."""

import json

import pandas as pd
import streamlit as st

from dashboard.services.session_manager import (
    get_active_context,
    get_viewer,
)

from src.governance.access_policy import (
    journey_in_scope,
)

from dashboard.services.assessment_service import (
    load_assessment_inventory,
    select_assessment_record,
    build_assessment_summary,
    build_portfolio_assessment_summary,
    build_module_evaluation_records,
    select_module_evaluation,
    build_prerequisite_gate_records,
    build_diagnostic_records,
    calculate_illustrative_score,
    validate_assessment_specification,
)

from dashboard.services.human_governance_service import (
    simulate_human_review,
    load_review_history,
    REVIEW_SCENARIOS,
)

from dashboard.services.replanning_service import (
    database_fingerprint,
)

from dashboard.services.replanning_simulation_service import (
    inspect_governed_currency,
)

from dashboard.components.assessment_charts import (
    build_assessment_inventory_chart,
    build_rubric_chart,
    build_prerequisite_gate_chart,
    build_review_transition_chart,
)

from dashboard.components.governance_metrics import (
    render_assessment_metrics,
    render_currency_metrics,
    render_review_metrics,
)


TAB_NAMES = [
    "Governance Overview",
    "Assessment Explorer",
    "Rubric Explorer",
    "Prerequisite Gates",
    "Independent Diagnostics",
    "Human Review Workbench",
    "Review History",
    "Authorization & Controls",
]


IDENTITY_KEY = "governance_identity"

REVIEW_KEY = "governance_review_result"

CURRENCY_KEY = "governance_currency_result"


SCENARIO_LABELS = {
    "AUTHORIZED_APPROVAL":
        "Authorized manager approval",

    "AUTHORIZED_REJECTION":
        "Authorized manager rejection",

    "MISSING_ACKNOWLEDGEMENT":
        "Missing unknown-feasibility acknowledgement",

    "PLANNER_APPROVAL":
        "Planner attempts approval",

    "SELF_REVIEW":
        "Creator attempts self-review",

    "CROSS_JOURNEY_SCOPE":
        "Reviewer outside journey scope",

    "DELEGATED_AGENT_REVIEW":
        "Delegated agent attempts human review",

    "CONTENT_FINGERPRINT_MISMATCH":
        "Incorrect revision fingerprint",
}


def context_identity(context, record):

    return (
        str(context.workspace),
        context.feature_release_id,
        record["journey_id"],
        record["revision_id"],
        database_fingerprint(context),
    )


def clear_results():

    for key in (
        IDENTITY_KEY,
        REVIEW_KEY,
        CURRENCY_KEY,
    ):

        st.session_state.pop(
            key,
            None,
        )


def synchronize_context(identity):

    if st.session_state.get(
        IDENTITY_KEY
    ) != identity:

        clear_results()

        st.session_state[
            IDENTITY_KEY
        ] = identity


def render_table(records):

    if not records:

        st.info(
            "No records available."
        )

        return

    st.dataframe(
        pd.DataFrame(records),
        width="stretch",
        hide_index=True,
    )

def render_overview(
    context,
    inventory,
    record,
):

    summary = build_assessment_summary(
        record
    )

    st.subheader(
        "Selected Revision Assessment Inventory"
    )

    render_assessment_metrics(
        summary
    )

    st.warning(
        "Assessment effort is unknown until approved. "
        "No assessment execution, recorded score or "
        "human sign-off is authorized by this view."
    )

    st.write(
        "**Duration policy:**",
        summary["duration_policy"],
    )

    st.write(
        "**Prerequisite policy:**",
        summary["prerequisite_policy"],
    )

    st.divider()

    st.subheader(
        "Authoritative Plan Currency"
    )

    st.caption(
        "Currency describes the current journey state, "
        "which may differ from the selected historical "
        "assessment revision."
    )

    if st.button(
        "Inspect Authoritative Plan Currency",
        key="governance_inspect_currency",
    ):

        st.session_state.pop(
            CURRENCY_KEY,
            None,
        )

        result = inspect_governed_currency(
            context,
            record["journey_id"],
        )

        st.session_state[
            CURRENCY_KEY
        ] = result

    result = st.session_state.get(
        CURRENCY_KEY
    )

    if result:

        projection = result[
            "projection"
        ]

        render_currency_metrics(
            projection
        )

        render_table(
            [
                {
                    "alert": alert,
                }

                for alert in projection["alerts"]
            ]
        )

        with st.expander(
            "Complete Authoritative Currency Projection"
        ):

            st.json(projection)

    st.divider()

    st.subheader(
        "Portfolio Assessment Inventory"
    )

    portfolio = build_portfolio_assessment_summary(
        inventory
    )

    columns = st.columns(4)

    columns[0].metric(
        "Portfolio Module Evaluations",
        portfolio["module_evaluations"],
    )

    columns[1].metric(
        "Portfolio Independent Diagnostics",
        portfolio["independent_assessments"],
    )

    columns[2].metric(
        "Portfolio Unknown Assessment Effort",
        portfolio["unknown_effort_count"],
    )

    columns[3].metric(
        "Portfolio Gated Modules",
        portfolio["prerequisite_gated_modules"],
    )

    st.plotly_chart(
        build_assessment_inventory_chart(
            portfolio["journeys"]
        ),
        width="stretch",
        key="governance_portfolio_inventory",
    )

    render_table(
        portfolio["journeys"]
    )

    st.caption(
        "Portfolio quantities select one latest "
        "revision per journey to avoid double counting."
    )

def render_assessment_explorer(record):

    st.subheader(
        "Module Evaluation Specifications"
    )

    modules = build_module_evaluation_records(
        record
    )

    reviewer_roles = sorted({
        row["reviewer_role"]
        for row in modules
    })

    selected_roles = st.multiselect(
        "Required Reviewer Role",
        options=reviewer_roles,
        default=reviewer_roles,
        key=(
            "governance_reviewer_roles_"
            + record["revision_id"]
        ),
    )

    gated_only = st.checkbox(
        "Show prerequisite-gated evaluations only",
        key="governance_gated_only",
    )

    filtered = [
        row for row in modules

        if row["reviewer_role"] in selected_roles

        and (
            not gated_only
            or row["prerequisite_gate_count"] > 0
        )
    ]

    render_table(filtered)

    if not filtered:

        return

    labels = {
        row["module_id"]:
            row["module_name"]

        for row in filtered
    }

    module_id = st.selectbox(
        "Inspect Module Evaluation",

        options=list(labels),

        format_func=lambda value: (
            value + " — " + labels[value]
        ),

        key=(
            "governance_module_evaluation_"
            + record["revision_id"]
        ),
    )

    evaluation = select_module_evaluation(
        record,
        module_id,
    )

    rubric = evaluation["rubric"]

    columns = st.columns(3)

    columns[0].metric(
        "Evaluation Review Status",
        evaluation["review_status"],
    )

    columns[1].metric(
        "Required Reviewer",
        rubric["reviewer_role"],
    )

    columns[2].metric(
        "Evaluation Pass Threshold",
        rubric["pass_threshold"],
    )

    st.write(
        "**Practical assessment task:**"
    )

    st.write(
        rubric["practical_task"]
    )

    st.write(
        "**Progression status:**",
        evaluation[
            "learning_progression_status"
        ],
    )

    st.write(
        "**Required prerequisite evaluations:**",
        evaluation[
            "prerequisite_pass_evaluation_ids"
        ],
    )

    st.info(
        "This is an evaluation specification, "
        "not a completed assessment."
    )

    with st.expander(
        "Complete Evaluation Contract"
    ):

        st.json(evaluation)

    st.download_button(
        "Download Evaluation Specification",

        data=json.dumps(
            evaluation,
            indent=2,
            allow_nan=False,
        ),

        file_name=(
            record["journey_id"]
            + "_"
            + module_id
            + "_evaluation.json"
        ),

        mime="application/json",

        key="governance_download_evaluation",
    )

def render_rubric_explorer(record):

    st.subheader(
        "Approved Assessment Rubrics"
    )

    modules = build_module_evaluation_records(
        record
    )

    if not modules:

        st.info(
            "No module rubrics available."
        )

        return

    labels = {
        row["module_id"]:
            row["module_name"]

        for row in modules
    }

    module_id = st.selectbox(
        "Select Rubric Module",

        options=list(labels),

        format_func=lambda value: (
            value + " — " + labels[value]
        ),

        key=(
            "governance_rubric_module_"
            + record["revision_id"]
        ),
    )

    evaluation = select_module_evaluation(
        record,
        module_id,
    )

    rubric = evaluation["rubric"]

    columns = st.columns(4)

    columns[0].metric(
        "Rubric ID",
        rubric["rubric_id"],
    )

    columns[1].metric(
        "Rubric Version",
        rubric["rubric_version"],
    )

    columns[2].metric(
        "Rubric Status",
        rubric["status"],
    )

    columns[3].metric(
        "Pass Threshold",
        rubric["pass_threshold"],
    )

    render_table(
        rubric["criteria"]
    )

    st.subheader(
        "Illustrative Score Calculator"
    )

    st.warning(
        "The following inputs are hypothetical. "
        "They are not employee assessment results "
        "and cannot create a human sign-off."
    )

    awarded = {}

    for index, criterion in enumerate(
        rubric["criteria"]
    ):

        name = criterion["criterion"]

        maximum = criterion[
            "maximum_score"
        ]

        awarded[name] = st.number_input(
            name,

            min_value=0,

            max_value=maximum,

            value=0,

            step=1,

            key=(
                "governance_score_"
                + record["revision_id"]
                + "_"
                + module_id
                + "_"
                + str(index)
            ),
        )

    score = calculate_illustrative_score(
        rubric,
        awarded,
    )

    columns = st.columns(3)

    columns[0].metric(
        "Illustrative Score",
        f'{score["total_score"]}/100',
    )

    columns[1].metric(
        "Numerical Threshold Met",
        str(
            score["numerical_threshold_met"]
        ),
    )

    columns[2].metric(
        "Assessment Pass Inferred",
        str(
            score["assessment_pass_inferred"]
        ),
    )

    st.plotly_chart(
        build_rubric_chart(
            rubric,
            score,
        ),

        width="stretch",

        key="governance_rubric_chart",
    )

    st.caption(
        "Even a hypothetical score of 100/100 "
        "does not authorize progression."
    )

    with st.expander(
        "Illustrative Calculation Contract"
    ):

        st.json(score)

def render_prerequisite_gates(record):

    st.subheader(
        "Human-signed Evaluation Dependencies"
    )

    modules = build_module_evaluation_records(
        record
    )

    gates = build_prerequisite_gate_records(
        record
    )

    summary = build_assessment_summary(
        record
    )

    columns = st.columns(3)

    columns[0].metric(
        "Selected Learning Modules",
        len(modules),
    )

    columns[1].metric(
        "Distinct Gated Modules",
        summary["prerequisite_gated_modules"],
    )

    columns[2].metric(
        "Individual Gate Relationships",
        len(gates),
    )

    st.plotly_chart(
        build_prerequisite_gate_chart(
            modules,
            gates,
        ),

        width="stretch",

        key="governance_prerequisite_graph",
    )

    st.caption(
        "Blue: no prerequisite evaluation gate. "
        "Amber: one or more prerequisite "
        "human-signed passes required. "
        "Neither colour indicates execution authority."
    )

    if not gates:

        st.info(
            "This journey has no prerequisite "
            "evaluation relationships."
        )

    else:

        render_table(gates)

        st.download_button(
            "Download Prerequisite Gate CSV",

            data=pd.DataFrame(
                gates
            ).to_csv(index=False),

            file_name=(
                record["journey_id"]
                + "_prerequisite_gates.csv"
            ),

            mime="text/csv",

            key="governance_download_gates",
        )

    st.warning(
        "A planned module completion date is not "
        "evidence of learning completion or "
        "assessment success."
    )

def render_independent_diagnostics(record):

    st.subheader(
        "Independent Diagnostic Requirements"
    )

    diagnostics = build_diagnostic_records(
        record
    )

    if not diagnostics:

        st.info(
            "No independent diagnostics required."
        )

        return

    render_table(diagnostics)

    for diagnostic in diagnostics:

        st.markdown(
            "### "
            + diagnostic["skill_id"]
            + " — "
            + diagnostic["skill_name"]
        )

        columns = st.columns(3)

        columns[0].metric(
            "Current Proficiency",
            "Unknown"
            if diagnostic["current_proficiency"]
            is None
            else diagnostic["current_proficiency"],
        )

        columns[1].metric(
            "Target Proficiency",
            diagnostic["target_level"],
        )

        columns[2].metric(
            "Diagnostic Status",
            diagnostic["review_status"],
        )

        st.write(
            "**Candidate learning modules:**",
            diagnostic["candidate_module_ids"],
        )

        st.write(
            "**Incidental selected modules:**",
            diagnostic[
                "incidental_selected_module_ids"
            ],
        )

        st.write(
            "**Design reason:**",
            diagnostic["design_reason"],
        )

        if diagnostic[
            "incidental_selected_module_ids"
        ]:

            st.warning(
                "A related learning module was "
                "selected for another planning reason. "
                "It does not establish the missing "
                "competency evidence."
            )

        st.info(
            "Assessment design, duration, rubric "
            "and reviewer assignment remain unresolved."
        )

def build_review_stage_records(result):

    records = []

    for stage, field in (
        ("Before Submission", "initial_currency"),
        ("After Submission", "pending_currency"),
        ("After Review Attempt", "final_currency"),
    ):

        projection = result[field]

        latest = projection[
            "latest_revision"
        ]

        effective = projection[
            "effective_approved_revision"
        ]

        records.append(
            {
                "stage": stage,

                "latest_version":
                    latest["version"],

                "latest_status":
                    latest["review_status"],

                "effective_approved_version":
                    effective["version"]
                    if effective else None,

                "currency":
                    projection["classification"],

                "event_aligned":
                    projection[
                        "approval_event_aligned"
                    ],

                "learning_execution_authorized":
                    projection[
                        "learning_execution_authorized"
                    ],

                "assessment_execution_authorized":
                    projection[
                        "assessment_execution_authorized"
                    ],
            }
        )

    return records


def render_human_review(
    context,
    inventory,
    record,
):

    st.subheader(
        "Isolated Human Review Simulation"
    )

    st.warning(
        "ACADEMIC SANDBOX ONLY. "
        "All principals are simulated identities. "
        "No authoritative approval, rejection or "
        "execution authorization will be persisted."
    )

    latest = select_assessment_record(
        inventory,
        record["journey_id"],
    )

    eligible = (
        record["revision_id"]
        == latest["revision_id"]

        and record["review_status"] == "DRAFT"

        and record["version"] > 1
    )

    if not eligible:

        st.info(
            "Review simulation is available only for "
            "the latest operational draft revision."
        )

        return

    scenario = st.selectbox(
        "Review Scenario",

        options=list(REVIEW_SCENARIOS),

        format_func=lambda value: (
            SCENARIO_LABELS[value]
        ),

        key="governance_review_scenario",
    )

    reason = st.text_area(
        "Review Reason",

        value=(
            "Academic governed review simulation"
        ),

        max_chars=256,

        key="governance_review_reason",
    )

    confirmed = st.checkbox(
        "I understand this is an isolated simulation",

        key="governance_sandbox_confirmation",
    )

    identity = (
        st.session_state[IDENTITY_KEY],
        scenario,
        reason,
    )

    cached = st.session_state.get(
        REVIEW_KEY
    )

    if (
        cached is not None
        and cached["identity"] != identity
    ):

        st.session_state.pop(
            REVIEW_KEY,
            None,
        )

    if st.button(
        "Execute Governed Review Simulation",

        type="primary",

        disabled=(
            not confirmed
            or not reason.strip()
        ),

        key="governance_execute_review",
    ):

        st.session_state.pop(
            REVIEW_KEY,
            None,
        )

        with st.spinner(
            "Creating isolated database and "
            "executing the governed review workflow..."
        ):

            result = simulate_human_review(
                context,
                record["journey_id"],
                scenario,
                reason=reason.strip(),
            )

        if result["revision_id"] != record["revision_id"]:

            raise ValueError(
                "Review result revision mismatch."
            )

        st.session_state[
            REVIEW_KEY
        ] = {
            "identity": identity,
            "result": result,
        }

    cached = st.session_state.get(
        REVIEW_KEY
    )

    if cached is None:

        return

    result = cached["result"]

    if result["outcome"] == "APPROVED":

        st.success(
            "The conditional plan was approved "
            "inside the isolated sandbox."
        )

    elif result["outcome"] == "REJECTED":

        st.warning(
            "The proposed plan was rejected "
            "inside the isolated sandbox."
        )

    else:

        st.warning(
            "The attempted review was denied: "
            + str(result["denial_reason"])
        )

    render_review_metrics(
        result
    )

    st.write(
        "**Simulated reviewer:**",
        result["reviewer_identity"],
    )

    st.write(
        "**Reviewer role:**",
        result["reviewer_role"],
    )

    st.write(
        "**Authorized journey scope:**",
        result["reviewer_scope"],
    )

    st.write(
        "**Acknowledged unknown feasibility:**",
        result["acknowledge_unknown"],
    )

    st.plotly_chart(
        build_review_transition_chart(
            result
        ),

        width="stretch",

        key="governance_review_lifecycle",
    )

    st.subheader(
        "Before and After Governance State"
    )

    render_table(
        build_review_stage_records(
            result
        )
    )

    render_currency_metrics(
        result["final_currency"],
        prefix="Sandbox ",
    )

    st.info(
        "This result describes a deleted simulation "
        "sandbox. The authoritative operational "
        "plan remains unchanged."
    )

    with st.expander(
        "Complete Review Simulation Evidence"
    ):

        st.json(result)

    st.download_button(
        "Download Review Simulation Evidence",

        data=json.dumps(
            result,
            indent=2,
            allow_nan=False,
        ),

        file_name=(
            record["journey_id"]
            + "_"
            + scenario.lower()
            + "_review_simulation.json"
        ),

        mime="application/json",

        key="governance_download_simulation",
    )

def render_review_history(
    context,
    record,
):

    st.subheader(
        "Authoritative Review History"
    )

    portfolio_history = st.checkbox(
        "Show all employee journeys",

        key="governance_all_history",
    )

    history = load_review_history(
        context,

        None
        if portfolio_history
        else record["journey_id"],
    )

    st.metric(
        "Authoritative History Records",
        len(history),
    )

    render_table(history)

    st.download_button(
        "Download Authoritative Review History",

        data=pd.DataFrame(
            history
        ).to_csv(index=False),

        file_name="authoritative_review_history.csv",

        mime="text/csv",

        key="governance_download_history",
    )

    st.divider()

    st.subheader(
        "Latest Sandbox Review History"
    )

    cached = st.session_state.get(
        REVIEW_KEY
    )

    if cached is None:

        st.info(
            "Execute a human review simulation "
            "to inspect its additional audit records."
        )

        return

    result = cached["result"]

    history = result[
        "new_review_history"
    ]

    st.metric(
        "Sandbox New History Records",
        len(history),
    )

    render_table(history)

    records = []

    for name, field in (
        ("Initial", "initial_counts"),
        ("After Submission", "pending_counts"),
        ("After Review Attempt", "final_counts"),
    ):

        records.append(
            {
                "stage": name,
                **result[field],
            }
        )

    st.subheader(
        "Transactional Record Reconciliation"
    )

    render_table(records)

    st.caption(
        "Sandbox history and authoritative history "
        "are intentionally displayed separately."
    )

def render_authorization_controls(record):

    st.subheader(
        "Human Review Authorization Model"
    )

    roles = [
        {
            "role": "EMPLOYEE",
            "submit": False,
            "approve": False,
            "reject": False,
        },
        {
            "role": "PLANNER",
            "submit": True,
            "approve": False,
            "reject": False,
        },
        {
            "role": "MANAGER",
            "submit": True,
            "approve": True,
            "reject": True,
        },
        {
            "role": "L_AND_D",
            "submit": True,
            "approve": True,
            "reject": True,
        },
        {
            "role": "ADMIN",
            "submit": False,
            "approve": False,
            "reject": False,
        },
        {
            "role": "SERVICE",
            "submit": False,
            "approve": False,
            "reject": False,
        },
    ]

    render_table(roles)

    st.caption(
        "Documented role capabilities from the "
        "original review authorization contract. "
        "Actual permission also requires a valid "
        "grant, purpose, journey scope and revision."
    )

    st.subheader(
        "Assessment Specification Integrity"
    )

    validation = validate_assessment_specification(
        record
    )

    render_table(
        [
            {
                "control": key,
                "result": str(value),
            }

            for key, value in validation.items()
        ]
    )

    st.subheader(
        "Governance Scenario Controls"
    )

    controls = [
        (
            "AUTHORIZED_APPROVAL",
            "Authorized reviewer and feasibility policy",
        ),
        (
            "AUTHORIZED_REJECTION",
            "Authorized rejection workflow",
        ),
        (
            "MISSING_ACKNOWLEDGEMENT",
            "Explicit unknown-feasibility acknowledgement",
        ),
        (
            "PLANNER_APPROVAL",
            "Role-based action authorization",
        ),
        (
            "SELF_REVIEW",
            "Separation of duties",
        ),
        (
            "CROSS_JOURNEY_SCOPE",
            "Resource-level journey authorization",
        ),
        (
            "DELEGATED_AGENT_REVIEW",
            "Human-only review grant",
        ),
        (
            "CONTENT_FINGERPRINT_MISMATCH",
            "Immutable revision identity binding",
        ),
    ]

    render_table(
        [
            {
                "scenario": scenario,
                "tested_control": control,
            }

            for scenario, control in controls
        ]
    )

    cached = st.session_state.get(
        REVIEW_KEY
    )

    if cached:

        result = cached["result"]

        st.subheader(
            "Actual Simulation Control Evidence"
        )

        render_review_metrics(
            result
        )

        st.write(
            "**Denial stage:**",
            result["denial_stage"],
        )

        st.write(
            "**Denial reason:**",
            result["denial_reason"],
        )

        with st.expander(
            "Review Receipts"
        ):

            st.json(
                {
                    "submission":
                        result["submit_receipt"],

                    "decision":
                        result["review_receipt"],

                    "replay":
                        result["replay_receipt"],
                }
            )

    st.warning(
        "This workbench demonstrates application "
        "governance controls. It is not a production "
        "authentication or identity management system."
    )

def render():

    st.title(
        "Assessment & Human Governance"
    )

    st.caption(
        "Evaluation specifications, approved rubrics, "
        "prerequisite gates and isolated human review."
    )

    context = get_active_context()

    if context is None:

        clear_results()

        st.info(
            "Run or load a successful pipeline "
            "execution in the Pipeline Control Center."
        )

        return

    try:

        inventory = load_assessment_inventory(
            context
        )

        if not inventory:

            clear_results()

            st.info(
                "No persisted assessment "
                "specifications are available."
            )

            return

        viewer = get_viewer()

        journeys = sorted({
            row["journey_id"]

            for row in inventory

            if journey_in_scope(viewer, row["journey_id"])
        })

        if not journeys:

            st.info(
                "No assessment journeys are in "
                "your access scope."
            )

            return

        journey = st.selectbox(
            "Employee Journey",

            options=journeys,

            key="governance_selected_journey",
        )

        revisions = sorted(
            [
                row for row in inventory

                if row["journey_id"] == journey
            ],

            key=lambda row: row["version"],

            reverse=True,
        )

        revision_index = {
            row["revision_id"]: row
            for row in revisions
        }

        revision_id = st.selectbox(
            "Assessment Revision",

            options=list(revision_index),

            format_func=lambda value: (
                "Version "
                + str(
                    revision_index[value]["version"]
                )
                + " — "
                + revision_index[value]["review_status"]
            ),

            key=(
                "governance_selected_revision_"
                + journey
            ),
        )

        record = select_assessment_record(
            inventory,
            journey,
            revision_id,
        )

        synchronize_context(
            context_identity(
                context,
                record,
            )
        )

        st.caption(
            "Feature release: "
            + context.feature_release_id
        )

        st.success(
            "Persisted assessment specifications "
            "loaded and validated."
        )

        tabs = st.tabs(
            TAB_NAMES
        )

        renderers = [
            lambda: render_overview(
                context,
                inventory,
                record,
            ),

            lambda: render_assessment_explorer(
                record,
            ),

            lambda: render_rubric_explorer(
                record,
            ),

            lambda: render_prerequisite_gates(
                record,
            ),

            lambda: render_independent_diagnostics(
                record,
            ),

            lambda: render_human_review(
                context,
                inventory,
                record,
            ),

            lambda: render_review_history(
                context,
                record,
            ),

            lambda: render_authorization_controls(
                record,
            ),
        ]

        for tab, renderer in zip(
            tabs,
            renderers,
        ):

            with tab:

                try:

                    renderer()

                except Exception as exc:

                    st.error(
                        "Governance section failed: "
                        + str(exc)
                    )

    except Exception as exc:

        st.error(
            "Assessment & Human Governance "
            "unavailable: "
            + str(exc)
        )
