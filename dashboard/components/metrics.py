"""Reusable dashboard KPI components."""

import streamlit as st

from dashboard.services.runtime_context import EXPECTED_STAGES


def render_pipeline_metrics(
    report: dict,
    elapsed_seconds: float | None = None,
) -> None:
    """Display pipeline execution KPIs."""

    stages = report.get("stages", [])

    successful_stages = sum(
        stage.get("status") == "SUCCESS"
        for stage in stages
    )

    monitoring = report.get("monitoring", {})

    duration = report.get(
        "total_stage_seconds"
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Pipeline Status",
        report.get("status", "UNKNOWN"),
    )

    col2.metric(
        "Successful Stages",
        f"{successful_stages}/{len(EXPECTED_STAGES)}",
    )

    col3.metric(
        "Stage Duration",
        f"{duration:.2f} s"
        if duration is not None
        else "N/A",
    )

    col4.metric(
        "Confirmed Events",
        monitoring.get(
            "unique_confirmed_events",
            "N/A",
        ),
    )

    if elapsed_seconds is not None:

        st.caption(
            f"Total observed process duration: "
            f"{elapsed_seconds:.3f} seconds"
        )


def render_monitoring_metrics(
    report: dict,
) -> None:
    """Display event and replanning monitoring KPIs."""

    monitoring = report.get("monitoring", {})

    if not monitoring:

        st.warning(
            "Monitoring results are unavailable."
        )

        return

    st.subheader("Event Processing & Replanning")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Total Deliveries",
        monitoring.get("total_deliveries", "N/A"),
    )

    col2.metric(
        "Successful Receipts",
        monitoring.get("successful_receipts", "N/A"),
    )

    col3.metric(
        "Repeated Receipts",
        monitoring.get("repeated_receipts", "N/A"),
    )

    col4.metric(
        "Unique Revisions",
        monitoring.get("unique_revisions", "N/A"),
    )

    col5, col6, col7, col8 = st.columns(4)

    col5.metric(
        "Infeasible Plans",
        monitoring.get("infeasible_plans", "N/A"),
    )

    col6.metric(
        "Unknown Feasibility",
        monitoring.get(
            "unknown_feasibility_plans",
            "N/A",
        ),
    )

    col7.metric(
        "Unallocated Learning",
        f"{monitoring['unallocated_learning_hours']} h"
        if "unallocated_learning_hours" in monitoring
        else "N/A",
    )

    col8.metric(
        "Automatic Approvals",
        monitoring.get("automatic_approvals", "N/A"),
    )

    alerts = monitoring.get("alerts", {})

    if alerts.get("delivery_failure"):

        st.error(
            "One or more event deliveries failed."
        )

    elif alerts.get("delivery_failure") is False:

        st.success(
            "No event delivery failures reported."
        )

    if alerts.get("infeasible_plan"):

        st.warning(
            "One or more learning plans are infeasible."
        )

    if alerts.get("unknown_feasibility"):

        st.warning(
            "Some learning plans have unresolved "
            "full feasibility."
        )

    st.caption(
        "Successful pipeline execution does not "
        "imply that every learning plan is feasible."
    )