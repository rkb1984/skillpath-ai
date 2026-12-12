"""Shared presentation utilities for SkillPath AI."""

import json

import pandas as pd
import streamlit as st


COLORS = {
    "primary": "#2563EB",
    "success": "#15803D",
    "warning": "#D97706",
    "danger": "#DC2626",
    "neutral": "#64748B",
    "light": "#CBD5E1",
    "completed": "#15803D",
    "allocated": "#2563EB",
    "unallocated": "#DC2626",
}


def format_hours(value):

    if value is None:
        return "Unknown"

    return f"{value:,.1f} h"


def format_percentage(value, decimals=1):

    if value is None:
        return "Unknown"

    return f"{value * 100:.{decimals}f}%"


def format_count(value):

    if value is None:
        return "Unknown"

    return f"{value:,}"


def format_boolean(value):

    if value is None:
        return "Unknown"

    return "Yes" if value else "No"


def compact_identifier(value, prefix_length=20):

    if not value:
        return "Unavailable"

    if len(value) <= prefix_length:
        return value

    return value[:prefix_length] + "..."


def render_page_header(title, description):

    st.title(title)

    st.caption(description)


def render_context_identity(context):

    with st.expander(
        "Active Execution and Decision Lineage",
        expanded=False,
    ):

        col1, col2 = st.columns(2)

        with col1:

            st.caption("Execution")

            st.code(
                context.run_directory.name
            )

            st.caption("Decision cutoff")

            st.write(
                context.decision_cutoff
            )

            st.caption("Source commit")

            st.code(
                context.source_commit
            )

        with col2:

            st.caption("Feature release")

            st.code(
                context.feature_release_id
            )

            st.caption("Quality run")

            st.code(
                context.quality_run_id
            )

            st.caption("Storage release")

            st.code(
                context.storage_release_id
            )


def render_recorded_evidence_notice():

    st.caption(
        "Metrics represent the selected synthetic pipeline execution. "
        "They are not live production telemetry."
    )


def render_json_download(
    label,
    payload,
    filename,
    key,
):

    st.download_button(
        label=label,
        data=json.dumps(
            payload,
            indent=2,
            allow_nan=False,
        ),
        file_name=filename,
        mime="application/json",
        key=key,
    )


def render_csv_download(
    label,
    records,
    filename,
    key,
):

    frame = pd.DataFrame(records)

    st.download_button(
        label=label,
        data=frame.to_csv(index=False),
        file_name=filename,
        mime="text/csv",
        key=key,
    )