"""Learning planner KPI presentation."""

import streamlit as st


def format_hours(value):

    if value is None:

        return "Unknown"

    return f"{value:.1f} h"


def format_percentage(value):

    if value is None:

        return "Unknown"

    return f"{value:.1%}"


def render_journey_metrics(summary):

    columns = st.columns(5)

    columns[0].metric(
        "Required Skills",
        summary["required_skills"],
    )

    columns[1].metric(
        "Observed Skills",
        summary["observed_skills"],
    )

    columns[2].metric(
        "Existing Strengths",
        summary["strength_count"],
    )

    columns[3].metric(
        "Development Gaps",
        summary["development_gap_count"],
    )

    columns[4].metric(
        "Assessments Required",
        summary["unknown_skills"],
    )


def render_attainment_metrics(summary):

    columns = st.columns(3)

    columns[0].metric(
        "Weighted Evidence Coverage",
        format_percentage(
            summary["weighted_coverage"]
        ),
    )

    columns[1].metric(
        "Lower Attainment Bound",
        format_percentage(
            summary["attainment_lower"]
        ),
    )

    columns[2].metric(
        "Upper Attainment Bound",
        format_percentage(
            summary["attainment_upper"]
        ),
    )


def render_recommendation_metrics(decision):

    columns = st.columns(4)

    columns[0].metric(
        "Selected Modules",
        len(decision["selected_modules"]),
    )

    columns[1].metric(
        "Learning Hours",
        format_hours(
            decision["learning_hours"]
        ),
    )

    columns[2].metric(
        "Development Coverage",
        (
            format_percentage(
                decision["coverage_ratio"]
            )
            if decision["coverage_ratio"] is not None
            else "N/A"
        ),
    )

    columns[3].metric(
        "Greedy Iterations",
        len(decision["selection_steps"]),
    )


def render_workload_metrics(workload):

    columns = st.columns(4)

    columns[0].metric(
        "Required Learning",
        format_hours(
            workload["learning_hours"]
        ),
    )

    columns[1].metric(
        "Baseline Capacity",
        format_hours(
            workload["baseline_capacity_hours"]
        ),
    )

    columns[2].metric(
        "Aggregate Slack",
        format_hours(
            workload["aggregate_slack_hours"]
        ),
    )

    columns[3].metric(
        "Aggregate Utilization",
        format_percentage(
            workload["aggregate_utilization"]
        ),
    )

    columns = st.columns(3)

    columns[0].metric(
        "Module Evaluations",
        workload["module_evaluations"],
    )

    columns[1].metric(
        "Independent Assessments",
        workload["independent_assessments"],
    )

    columns[2].metric(
        "Activities with Unknown Effort",
        workload["unknown_effort_count"],
    )

    status = workload[
        "aggregate_capacity_status"
    ]

    if status == "INSUFFICIENT_AGGREGATE":

        st.error(
            "The selected module workload exceeds "
            "baseline aggregate learning capacity."
        )

    elif status == "FITS_AGGREGATE":

        st.success(
            "Selected module workload fits within "
            "baseline aggregate capacity."
        )

    else:

        st.warning(
            "Aggregate capacity sufficiency "
            "cannot be established."
        )

    if workload["assessment_duration_hours"] is None:

        st.warning(
            "Evaluation and assessment durations "
            "remain unknown and are excluded "
            "from the module workload."
        )

    st.info(
        "Aggregate capacity analysis does not establish "
        "finite-capacity schedule feasibility."
    )