"""Integrated executive decision-support workbench."""

import streamlit as st
import pandas as pd

from dashboard.services.session_manager import (
    get_active_context,
)

from dashboard.services.executive_overview_service import (
    load_executive_overview,
)

from dashboard.components.common_ui import (
    format_hours,
    format_percentage,
    render_page_header,
    render_context_identity,
    render_recorded_evidence_notice,
    render_json_download,
    render_csv_download,
)

from dashboard.components.executive_metrics import (
    render_primary_scorecard,
    render_competency_metrics,
    render_portfolio_metrics,
    render_governance_metrics,
    render_system_health_metrics,
)

from dashboard.components.executive_charts import (
    build_journey_readiness_chart,
    build_competency_interval_chart,
    build_skill_readiness_chart,
    build_portfolio_workload_chart,
    build_portfolio_capacity_waterfall,
    build_journey_shortage_chart,
    build_governance_exposure_chart,
    build_assessment_readiness_chart,
    build_quality_reconciliation_chart,
    build_feature_inventory_chart,
    build_pipeline_duration_chart,
)


TAB_NAMES = [
    "Executive Scorecard",
    "Competency Readiness",
    "Learning Portfolio",
    "Operational Risk",
    "Governance Readiness",
    "Data & System Health",
    "Decision Traceability",
]


def show_chart(figure, key):

    st.plotly_chart(
        figure,
        width="stretch",
        key=key,
    )


def show_table(records):

    st.dataframe(
        pd.DataFrame(records),
        width="stretch",
        hide_index=True,
    )

def render_welcome():

    st.subheader(
        "Enterprise Competency & Learning Planning Platform"
    )

    st.info(
        "Architecture demonstration using synthetic enterprise data."
    )

    st.warning(
        "No active pipeline execution. "
        "Open Pipeline Control Center to activate a successful run."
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

def render_exception_table(records):

    display = [
        {
            "Severity": row["severity"],
            "Journey": row["journey_id"],
            "Exception": row["exception_code"],
            "Business impact": row["business_impact"],
            "Recommended intervention":
                row["recommended_intervention"],
            "Source": row["source_component"],
        }
        for row in records
    ]

    show_table(display)


def render_scorecard_tab(model):

    st.subheader("Executive Decision Scorecard")

    render_primary_scorecard(model)

    critical = [
        row for row in model["exceptions"]
        if row["severity"] == "CRITICAL"
    ]

    for row in critical:

        st.error(
            f'{row["journey_id"]}: '
            f'{row["business_impact"]} '
            f'{row["recommended_intervention"]}'
        )

    st.caption(
        "The workload metrics describe the latest operational "
        "candidates, not necessarily effective approved plans."
    )

    col1, col2 = st.columns(2)

    with col1:

        show_chart(
            build_portfolio_workload_chart(
                model["operational"]
            ),
            "executive_scorecard_workload",
        )

    with col2:

        show_chart(
            build_competency_interval_chart(
                model["competency"]
            ),
            "executive_scorecard_competency",
        )

    st.subheader(
        "Prioritized Management Exceptions"
    )

    col1, col2, col3 = st.columns(3)

    for column, severity in (
        (col1, "CRITICAL"),
        (col2, "HIGH"),
        (col3, "MEDIUM"),
    ):

        column.metric(
            f"{severity.title()} Exceptions",
            sum(
                row["severity"] == severity
                for row in model["exceptions"]
            ),
        )

    render_exception_table(
        model["exceptions"]
    )

    st.caption(
        "Exception severity is a dashboard reporting policy, "
        "not a backend approval or execution policy."
    )

    render_csv_download(
        "Download Management Exception Register",
        model["exceptions"],
        "executive_management_exceptions.csv",
        "executive_download_exceptions",
    )

    st.divider()

    render_system_health_metrics(
        model["data_health"],
        model["system_health"],
    )

def render_competency_tab(model):

    competency = model["competency"]

    st.subheader(
        "Portfolio Competency Readiness"
    )

    render_competency_metrics(
        competency
    )

    st.info(
        "Attainment bounds preserve uncertainty from missing "
        "competency evidence. They are not statistical "
        "confidence intervals or future performance predictions."
    )

    col1, col2 = st.columns(2)

    with col1:

        show_chart(
            build_competency_interval_chart(
                competency
            ),
            "executive_competency_interval",
        )

    with col2:

        show_chart(
            build_skill_readiness_chart(
                competency
            ),
            "executive_skill_classification",
        )

    st.subheader(
        "Journey Competency Summary"
    )

    show_table([
        {
            "Journey": row["journey_id"],
            "Use case": row["journey_type"],
            "Target role": row["target_role_id"],
            "Required skills": row["required_skills"],
            "Observed skills": row["observed_skills"],
            "Unknown skills": row["unknown_skills"],
            "Evidence coverage": format_percentage(
                row["weighted_coverage"]
            ),
            "Lower attainment": format_percentage(
                row["attainment_lower"]
            ),
            "Upper attainment": format_percentage(
                row["attainment_upper"]
            ),
        }
        for row in competency["journeys"]
    ])

    st.subheader(
        "Underlying Required Competencies"
    )

    gaps = model["baseline"]["skill_gaps"]

    options = [
        "All journeys",
        *sorted({
            row["journey_id"]
            for row in gaps
        }),
    ]

    selected = st.selectbox(
        "Filter Competency Journey",
        options,
        key="executive_competency_journey",
    )

    filtered = [
        row for row in gaps
        if selected == "All journeys"
        or row["journey_id"] == selected
    ]

    show_table(filtered)

    render_csv_download(
        "Download Competency Detail",
        filtered,
        "executive_competency_detail.csv",
        "executive_download_competencies",
    )

def render_learning_tab(model):

    operations = model["operational"]

    baseline = model["baseline"]

    st.subheader(
        "Learning Workload and Capacity"
    )

    render_portfolio_metrics(
        operations
    )

    st.warning(
        "Learning workload excludes unapproved assessment duration. "
        "Allocation is conditional and does not reserve capacity."
    )

    col1, col2 = st.columns(2)

    with col1:

        show_chart(
            build_portfolio_workload_chart(
                operations
            ),
            "executive_learning_workload",
        )

    with col2:

        show_chart(
            build_portfolio_capacity_waterfall(
                operations
            ),
            "executive_learning_capacity",
        )

    show_chart(
        build_journey_shortage_chart(
            operations
        ),
        "executive_learning_shortages",
    )

    st.subheader(
        "Baseline Recommendation Portfolio"
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Recommended Module Assignments",
        baseline["selected_modules"],
    )

    col2.metric(
        "Development Requirements",
        baseline["development_requirements"],
    )

    col3.metric(
        "Baseline Required Learning",
        format_hours(
            baseline["required_hours"]
        ),
    )

    show_table(
        baseline["journeys"]
    )

    render_csv_download(
        "Download Baseline Learning Portfolio",
        baseline["journeys"],
        "executive_baseline_learning.csv",
        "executive_download_baseline",
    )

def render_operational_tab(model):

    operations = model["operational"]

    st.subheader(
        "Operational Disruption Impact"
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Recorded Operational Events",
        operations["unique_event_count"],
    )

    col2.metric(
        "Calendar Capacity Loss",
        format_hours(
            -operations["capacity_delta_hours"]
        ),
    )

    col3.metric(
        "Additional Learning Shortage",
        format_hours(
            operations["unallocated_delta_hours"]
        ),
    )

    col4.metric(
        "Infeasible Candidates",
        operations["infeasible_journeys"],
    )

    show_chart(
        build_journey_shortage_chart(
            operations
        ),
        "executive_operational_shortage",
    )

    rows = []

    for row in operations["journeys"]:

        rows.append({
            "Journey": row["journey_id"],
            "Event IDs": ", ".join(
                row["event_ids"]
            ),
            "Scenario as-of": row["as_of"],
            "Baseline capacity": row[
                "original_capacity_hours"
            ],
            "Revised capacity": row[
                "revised_capacity_hours"
            ],
            "Eligible capacity": row[
                "eligible_capacity_hours"
            ],
            "Revised allocation": row[
                "after_allocated_hours"
            ],
            "Revised shortage": row[
                "after_unallocated_hours"
            ],
            "Feasibility": row[
                "after_full_feasibility"
            ],
        })

    show_table(rows)

    st.caption(
        "Each operational candidate is evaluated at its recorded "
        "scenario as-of time. These synthetic event scenarios "
        "do not represent a common live business timestamp."
    )

    st.subheader(
        "Operational Timeline Changes"
    )

    for row in operations["journeys"]:

        with st.expander(
            f'{row["journey_id"]} — Completion Anchor',
        ):

            st.json(
                row["completion_anchor_change"]
            )

    st.subheader(
        "Management Exception Explorer"
    )

    selected = st.multiselect(
        "Filter Exception Severity",
        [
            "CRITICAL",
            "HIGH",
            "MEDIUM",
            "LOW",
        ],
        default=[
            "CRITICAL",
            "HIGH",
            "MEDIUM",
        ],
        key="executive_exception_severity",
    )

    filtered = [
        row for row in model["exceptions"]
        if row["severity"] in selected
    ]

    render_exception_table(filtered)

    render_json_download(
        "Download Filtered Exception Evidence",
        filtered,
        "executive_exception_evidence.json",
        "executive_download_exception_evidence",
    )

def render_governance_tab(model):

    governance = model["governance"]

    assessment = model["assessment"]

    st.subheader(
        "Authoritative Governance Exposure"
    )

    render_governance_metrics(
        governance
    )

    st.info(
        "Governance metrics come from isolated reads of authoritative "
        "operational records using the existing backend currency service. "
        "Human review simulations are excluded."
    )

    col1, col2 = st.columns(2)

    with col1:

        show_chart(
            build_governance_exposure_chart(
                governance
            ),
            "executive_governance_currency",
        )

    with col2:

        show_chart(
            build_assessment_readiness_chart(
                assessment
            ),
            "executive_governance_assessments",
        )

    st.subheader(
        "Assessment Execution Readiness"
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Module Evaluations",
        assessment["module_evaluations"],
    )

    col2.metric(
        "Independent Diagnostics",
        assessment["independent_assessments"],
    )

    col3.metric(
        "Unknown Assessment Activities",
        assessment["unknown_effort_count"],
    )

    col4.metric(
        "Recorded Human Sign-offs",
        assessment["recorded_signoffs"],
    )

    show_table([
        {
            "Journey": row["journey_id"],
            "Currency": row["classification"],
            "Latest version": row[
                "latest_revision_version"
            ],
            "Latest review state": row[
                "latest_review_status"
            ],
            "Latest feasibility": row[
                "latest_full_feasibility"
            ],
            "Effective approved version": row[
                "effective_approved_version"
            ],
            "Event aligned": row[
                "approval_event_aligned"
            ],
            "Management intervention": row[
                "management_intervention_required"
            ],
        }
        for row in governance["journeys"]
    ])

    render_json_download(
        "Download Governance Exposure",
        governance,
        "executive_governance_exposure.json",
        "executive_download_governance",
    )

def render_health_tab(model):

    health = model["data_health"]

    system = model["system_health"]

    monitoring = system[
        "recorded_monitoring"
    ]

    st.subheader(
        "Data Quality and System Reliability"
    )

    render_recorded_evidence_notice()

    render_system_health_metrics(
        health,
        system,
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Input Records",
        health["input_records"],
    )

    col2.metric(
        "Accepted Records",
        health["accepted_records"],
    )

    col3.metric(
        "Quarantined Records",
        health["quarantined_records"],
    )

    col4.metric(
        "Deferred Records",
        health["deferred_records"],
    )

    col1, col2 = st.columns(2)

    with col1:

        show_chart(
            build_quality_reconciliation_chart(
                health
            ),
            "executive_health_quality",
        )

    with col2:

        show_chart(
            build_feature_inventory_chart(
                health
            ),
            "executive_health_features",
        )

    st.subheader(
        "Recorded Pipeline Reliability"
    )

    show_chart(
        build_pipeline_duration_chart(
            system
        ),
        "executive_pipeline_durations",
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Event Deliveries",
        monitoring["total_deliveries"],
    )

    col2.metric(
        "Successful Receipts",
        monitoring["successful_receipts"],
    )

    col3.metric(
        "Repeated Receipts",
        monitoring["repeated_receipts"],
    )

    col4.metric(
        "Automatic Approvals",
        monitoring["automatic_approvals"],
    )

    st.subheader(
        "Feature Integrity Controls"
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Recorded Feature Audit",
        health["recorded_feature_audit_status"],
    )

    col2.metric(
        "Fresh Canonical Files Verified",
        health["fresh_canonical_files_verified"],
    )

    col3.metric(
        "Recorded Audit Protected Files",
        health["recorded_audit_protected_files"],
    )

    st.caption(
        "Fresh canonical manifest hash checks supplement, "
        "but do not repeat, the recorded full feature-store audit."
    )

    with st.expander(
        "Dataset-level Quality Reconciliation"
    ):

        show_table(
            health["dataset_records"]
        )

    with st.expander(
        "Recorded Event Monitoring"
    ):

        st.json(monitoring)

    with st.expander(
        "Recorded Pipeline Stage Results"
    ):

        st.json(
            system["stages"]
        )

    render_json_download(
        "Download System Health Evidence",
        {
            "data_health": health,
            "system_health": system,
        },
        "executive_system_health.json",
        "executive_download_system_health",
    )

def render_traceability_tab(model):

    lineage = model["lineage"]

    reconciliation = model[
        "reconciliation"
    ]

    integrity = model["integrity"]

    st.subheader(
        "Executive Decision Traceability"
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Cross-service Reconciliation",
        reconciliation["status"],
    )

    col2.metric(
        "Reconciliation Controls",
        reconciliation["check_count"],
    )

    col3.metric(
        "Persisted Plan Revisions",
        lineage["revision_count"],
    )

    if integrity[
        "authoritative_database_unchanged"
    ]:

        st.success(
            "Authoritative operational database fingerprint unchanged."
        )

    st.subheader(
        "Runtime and Feature Lineage"
    )

    st.json({
        key: value
        for key, value in lineage.items()
        if key != "revisions"
    })

    st.subheader(
        "Operational Revision Inventory"
    )

    show_table(
        lineage["revisions"]
    )

    st.subheader(
        "Cross-service Validation Certificate"
    )

    show_table(
        reconciliation["checks"]
    )

    st.subheader(
        "Read-only Reporting Controls"
    )

    st.json(integrity)

    render_json_download(
        "Download Executive Decision Evidence",
        model,
        "executive_decision_evidence.json",
        "executive_download_complete_model",
    )

    render_csv_download(
        "Download Reconciliation Certificate",
        reconciliation["checks"],
        "executive_reconciliation_certificate.csv",
        "executive_download_reconciliation",
    )

def render():

    render_page_header(
        "SkillPath AI",
        "Executive Overview — Enterprise Competency and Learning Planning",
    )

    context = get_active_context()

    if context is None:

        render_welcome()

        return

    render_context_identity(context)

    try:

        with st.spinner(
            "Reconciling executive decision evidence..."
        ):

            model = load_executive_overview(
                context
            )

    except Exception as exc:

        st.error(
            "Executive reporting is unavailable because "
            "the selected runtime could not be reconciled."
        )

        st.caption(
            f"{type(exc).__name__}: {exc}"
        )

        return

    st.success(
        f'Executive decision evidence validated — '
        f'{model["reconciliation"]["check_count"]} '
        "reconciliation controls passed."
    )

    tabs = st.tabs(TAB_NAMES)

    renderers = [
        render_scorecard_tab,
        render_competency_tab,
        render_learning_tab,
        render_operational_tab,
        render_governance_tab,
        render_health_tab,
        render_traceability_tab,
    ]

    for tab, renderer in zip(
        tabs,
        renderers,
        strict=True,
    ):

        with tab:

            renderer(model)

