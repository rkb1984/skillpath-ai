"""Learning schedule KPI presentation."""

import streamlit as st

from dashboard.components.learning_metrics import (
    format_hours,
    format_percentage,
)


def render_schedule_metrics(summary):

    columns = st.columns(4)

    columns[0].metric(
        "Required Learning",
        format_hours(
            summary["required_hours"]
        ),
    )

    columns[1].metric(
        "Allocated Learning",
        format_hours(
            summary["allocated_hours"]
        ),
    )

    columns[2].metric(
        "Unallocated Learning",
        format_hours(
            summary["unallocated_hours"]
        ),
    )

    columns[3].metric(
        "Workload Allocation Rate",
        format_percentage(
            summary["allocation_ratio"]
        ),
    )

    columns = st.columns(4)

    columns[0].metric(
        "Known Baseline Capacity",
        format_hours(
            summary["capacity_hours"]
        ),
    )

    columns[1].metric(
        "Unused Capacity",
        format_hours(
            summary["unused_capacity_hours"]
        ),
    )

    columns[2].metric(
        "Capacity Utilization",
        format_percentage(
            summary["capacity_utilization"]
        ),
    )

    columns[3].metric(
        "Full Feasibility",
        summary["full_feasibility"],
    )


def render_module_metrics(summary):

    columns = st.columns(4)

    columns[0].metric(
        "Recommended Modules",
        summary["total_modules"],
    )

    columns[1].metric(
        "Fully Allocated Modules",
        summary["fully_allocated_modules"],
    )

    columns[2].metric(
        "Partially Allocated Modules",
        summary["partially_allocated_modules"],
    )

    columns[3].metric(
        "Unallocated Modules",
        summary["unallocated_modules"],
    )


def render_feasibility_status(summary):

    status = summary["full_feasibility"]

    if status == "INFEASIBLE":

        st.warning(
            "The baseline learning schedule is infeasible "
            "under the available workload, capacity "
            "and development coverage constraints."
        )

    elif status == "UNKNOWN":

        st.warning(
            "Full learning feasibility remains unknown. "
            "One or more required quantities or "
            "assessment durations are unresolved."
        )

    elif status == "FEASIBLE":

        st.success(
            "The backend classified the "
            "conditional schedule as feasible."
        )

    else:

        st.info(
            f"Full feasibility: {status}"
        )

    st.caption(
        "A validated conditional schedule is not "
        "an authorization to execute learning "
        "or reserve employee capacity."
    )


def render_portfolio_metrics(summary):

    columns = st.columns(4)

    columns[0].metric(
        "Actionable Journeys",
        summary["journey_count"],
    )

    columns[1].metric(
        "Portfolio Required Hours",
        format_hours(
            summary["required_hours"]
        ),
    )

    columns[2].metric(
        "Portfolio Allocated Hours",
        format_hours(
            summary["allocated_hours"]
        ),
    )

    columns[3].metric(
        "Portfolio Unallocated Hours",
        format_hours(
            summary["unallocated_hours"]
        ),
    )

    columns = st.columns(4)

    columns[0].metric(
        "Portfolio Capacity",
        format_hours(
            summary["capacity_hours"]
        ),
    )

    columns[1].metric(
        "Portfolio Unused Capacity",
        format_hours(
            summary["unused_capacity_hours"]
        ),
    )

    columns[2].metric(
        "Portfolio Allocation Rate",
        format_percentage(
            summary["allocation_ratio"]
        ),
    )

    columns[3].metric(
        "Infeasible Journeys",
        summary["infeasible_journeys"],
    )

    columns = st.columns(3)

    columns[0].metric(
        "Unknown Feasibility Journeys",
        summary["unknown_feasibility_journeys"],
    )

    columns[1].metric(
        "Feasible Journeys",
        summary["feasible_journeys"],
    )

    columns[2].metric(
        "Activities with Unknown Effort",
        summary["unknown_effort_count"],
    )