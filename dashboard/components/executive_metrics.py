"""Executive KPI presentation components."""

import streamlit as st

from dashboard.components.common_ui import (
    format_hours,
    format_percentage,
    format_count,
)


def render_primary_scorecard(model):

    score = model["scorecard"]

    operations = model["operational"]

    before_ratio = operations[
        "before_allocation_ratio"
    ]

    after_ratio = operations[
        "after_allocation_ratio"
    ]

    allocation_delta = (
        f"{(after_ratio - before_ratio) * 100:+.1f} pp"
        if (
            before_ratio is not None
            and after_ratio is not None
        )
        else None
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Actionable Journeys",
        (
            f'{score["actionable_journeys"]} / '
            f'{score["total_journeys"]}'
        ),
        help=(
            "Journeys eligible for planning review. "
            "This does not imply approval."
        ),
    )

    col2.metric(
        "Revised Allocation Rate",
        format_percentage(
            score["revised_allocation_ratio"]
        ),
        delta=allocation_delta,
    )

    col3.metric(
        "Revised Learning Shortage",
        format_hours(
            score["revised_shortage_hours"]
        ),
        delta=(
            f'{score["shortage_increase_hours"]:+.1f} h'
        ),
        delta_color="inverse",
    )

    col4.metric(
        "Governance Intervention Journeys",
        format_count(
            score["governance_intervention_journeys"]
        ),
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Required Learning",
        format_hours(
            score["required_learning_hours"]
        ),
    )

    col2.metric(
        "Weighted Evidence Coverage",
        format_percentage(
            score["weighted_evidence_coverage"]
        ),
    )

    col3.metric(
        "Unknown Assessment Effort",
        format_count(
            score["unknown_assessment_effort"]
        ),
        help="Count of activities, not hours.",
    )

    col4.metric(
        "Event-aligned Approvals",
        format_count(
            score["event_aligned_approvals"]
        ),
    )


def render_competency_metrics(competency):

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Required Competencies",
        competency["required_skills"],
    )

    col2.metric(
        "Observed Competencies",
        competency["observed_skills"],
    )

    col3.metric(
        "Development Gaps",
        competency["development_gap_count"],
    )

    col4.metric(
        "Unknown Competencies",
        competency["unknown_skills"],
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Portfolio Evidence Coverage",
        format_percentage(
            competency["weighted_coverage"]
        ),
    )

    col2.metric(
        "Attainment Lower Bound",
        format_percentage(
            competency["attainment_lower"]
        ),
    )

    col3.metric(
        "Attainment Upper Bound",
        format_percentage(
            competency["attainment_upper"]
        ),
    )


def render_portfolio_metrics(operational):

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Baseline Calendar Capacity",
        format_hours(
            operational["original_capacity_hours"]
        ),
    )

    col2.metric(
        "Revised Calendar Capacity",
        format_hours(
            operational["revised_capacity_hours"]
        ),
    )

    col3.metric(
        "Time-fence Exclusion",
        format_hours(
            operational["excluded_capacity_hours"]
        ),
    )

    col4.metric(
        "Eligible Revised Capacity",
        format_hours(
            operational["eligible_capacity_hours"]
        ),
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Baseline Allocation",
        format_hours(
            operational["before_allocated_hours"]
        ),
    )

    col2.metric(
        "Revised Allocation",
        format_hours(
            operational["after_allocated_hours"]
        ),
    )

    col3.metric(
        "Baseline Shortage",
        format_hours(
            operational["before_unallocated_hours"]
        ),
    )

    col4.metric(
        "Revised Shortage",
        format_hours(
            operational["after_unallocated_hours"]
        ),
    )


def render_governance_metrics(governance):

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Effective Approved Plans",
        governance["effective_approved_revisions"],
    )

    col2.metric(
        "Outdated Approvals",
        governance["outdated_approvals"],
    )

    col3.metric(
        "Journeys Without Approval",
        governance["journeys_without_approval"],
    )

    col4.metric(
        "Latest Draft Revisions",
        governance["latest_draft_revisions"],
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Learning Execution Authorized",
        governance["learning_execution_authorized"],
    )

    col2.metric(
        "Assessment Execution Authorized",
        governance["assessment_execution_authorized"],
    )

    col3.metric(
        "Authoritative Review Records",
        governance["authoritative_review_history_count"],
    )


def render_system_health_metrics(
    health,
    system,
):

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Data Acceptance Rate",
        format_percentage(
            health["acceptance_ratio"],
            decimals=2,
        ),
    )

    col2.metric(
        "Published Feature Records",
        health["feature_record_count"],
    )

    col3.metric(
        "Successful Pipeline Stages",
        (
            f'{system["successful_stages"]} / '
            f'{system["pipeline_stages"]}'
        ),
    )

    col4.metric(
        "Recorded Event Success Rate",
        format_percentage(
            system["event_success_ratio"]
        ),
    )