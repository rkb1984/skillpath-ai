"""Business metrics for operational replanning."""

import streamlit as st


def hours(value):

    if value is None:
        return "Unknown"

    return f"{value:,.1f} h"


def percentage(value):

    if value is None:
        return "N/A"

    return f"{value:.1%}"


def render_impact_metrics(summary):

    columns = st.columns(4)

    columns[0].metric(
        "Original Capacity",
        hours(
            summary["original_capacity_hours"]
        ),
    )

    columns[1].metric(
        "Revised Calendar Capacity",
        hours(
            summary["revised_capacity_hours"]
        ),

        delta=hours(
            summary["capacity_delta_hours"]
        ),
    )

    columns[2].metric(
        "Time-fence Exclusion",
        hours(
            summary["excluded_capacity_hours"]
        ),
    )

    columns[3].metric(
        "Eligible Revised Capacity",
        hours(
            summary["eligible_capacity_hours"]
        ),
    )

    columns = st.columns(4)

    columns[0].metric(
        "Required Learning",
        hours(
            summary["required_hours"]
        ),
    )

    columns[1].metric(
        "Baseline Allocation",
        hours(
            summary["before_allocated_hours"]
        ),
    )

    columns[2].metric(
        "Revised Allocation",
        hours(
            summary["after_allocated_hours"]
        ),

        delta=hours(
            summary["allocation_delta_hours"]
        ),
    )

    columns[3].metric(
        "Revised Shortage",
        hours(
            summary["after_unallocated_hours"]
        ),

        delta=hours(
            summary["unallocated_delta_hours"]
        ),

        delta_color="inverse",
    )

    columns = st.columns(4)

    columns[0].metric(
        "Baseline Allocation Rate",
        percentage(
            summary["before_allocation_ratio"]
        ),
    )

    columns[1].metric(
        "Revised Allocation Rate",
        percentage(
            summary["after_allocation_ratio"]
        ),
    )

    columns[2].metric(
        "Full Feasibility",
        summary["after_full_feasibility"],
    )

    movement = summary[
        "completion_anchor_change"
    ]

    delay = movement["delta_days"]

    columns[3].metric(
        "Completion Anchor Movement",

        (
            f"{delay:+d} days"
            if delay is not None
            else movement["movement"]
        ),
    )


def render_work_reconciliation(summary):

    columns = st.columns(4)

    columns[0].metric(
        "Completed Effort",
        hours(
            summary["completed_hours"]
        ),
    )

    columns[1].metric(
        "Protected Effort",
        hours(
            summary["protected_hours"]
        ),
    )

    columns[2].metric(
        "Flexible Allocation",
        hours(
            summary["flexible_allocated_hours"]
        ),
    )

    columns[3].metric(
        "Protected Overload",
        hours(
            summary["protected_overload_hours"]
        ),
    )


def render_simulation_metrics(result):

    recovered = (
        result["simulated_allocated_hours"]
        - result["recorded_allocated_hours"]
    )

    reduction = (
        result["recorded_shortage_hours"]
        - result["simulated_shortage_hours"]
    )

    columns = st.columns(4)

    columns[0].metric(
        "Simulated Eligible Capacity",
        hours(
            result["simulated_eligible_capacity_hours"]
        ),
    )

    columns[1].metric(
        "Simulated Allocation",
        hours(
            result["simulated_allocated_hours"]
        ),
    )

    columns[2].metric(
        "Simulated Shortage",
        hours(
            result["simulated_shortage_hours"]
        ),
    )

    columns[3].metric(
        "Recovered Learning Effort",
        hours(recovered),
    )

    columns = st.columns(3)

    columns[0].metric(
        "Shortage Reduction",
        hours(reduction),
    )

    columns[1].metric(
        "Simulated Feasibility",
        result["simulated_feasibility"],
    )

    columns[2].metric(
        "Fresh Independent Validation",
        result["independent_validation"],
    )