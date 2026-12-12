"""Reusable quality dashboard metrics."""

import streamlit as st

from dashboard.services.quality_service import (
    QualitySummary,
)


def format_rate(value: float | None) -> str:

    return (
        f"{value:.2f}%"
        if value is not None
        else "N/A"
    )


def render_quality_metrics(
    summary: QualitySummary,
) -> None:

    columns = st.columns(5)

    columns[0].metric(
        "Input Records",
        summary.input_records,
    )

    columns[1].metric(
        "Accepted",
        summary.accepted_records,
    )

    columns[2].metric(
        "Quarantined",
        summary.quarantined_records,
    )

    columns[3].metric(
        "Deferred",
        summary.deferred_records,
    )

    columns[4].metric(
        "Acceptance Rate",
        format_rate(summary.acceptance_rate),
    )

    columns = st.columns(4)

    columns[0].metric(
        "Quarantine Rate",
        format_rate(summary.quarantine_rate),
    )

    columns[1].metric(
        "Deferral Rate",
        format_rate(summary.deferral_rate),
    )

    columns[2].metric(
        "Pending Review",
        summary.pending_review_records,
    )

    columns[3].metric(
        "Sanitized Documents",
        summary.sanitized_documents,
    )

    if summary.reconciliation_passed:

        st.success(
            f"Record reconciliation passed: "
            f"{summary.input_records} = "
            f"{summary.accepted_records} + "
            f"{summary.quarantined_records} + "
            f"{summary.deferred_records}"
        )

    else:

        st.error(
            "Record reconciliation failed."
        )

    st.caption(
        "Pending review records are a subset of "
        "accepted records, not a separate disposition."
    )