"""Metrics for assessment and human governance."""

import streamlit as st


def render_assessment_metrics(summary):

    columns = st.columns(4)

    columns[0].metric(
        "Module Evaluations",
        summary["module_evaluations"],
    )

    columns[1].metric(
        "Independent Diagnostics",
        summary["independent_assessments"],
    )

    columns[2].metric(
        "Total Assessment Activities",
        summary["total_assessment_activities"],
    )

    columns[3].metric(
        "Unknown Assessment Effort",
        summary["unknown_effort_count"],
    )

    columns = st.columns(4)

    columns[0].metric(
        "Prerequisite-gated Modules",
        summary["prerequisite_gated_modules"],
    )

    columns[1].metric(
        "Prerequisite Gate Relationships",
        summary["prerequisite_gate_count"],
    )

    columns[2].metric(
        "Recorded Sign-offs",
        summary["recorded_signoffs"],
    )

    columns[3].metric(
        "Executable Assessments",
        summary["executable_assessments"],
    )

    columns = st.columns(3)

    columns[0].metric(
        "Assigned Reviewers",
        summary["reviewers_assigned"],
    )

    columns[1].metric(
        "Recorded Scores",
        summary["recorded_scores"],
    )

    duration = summary[
        "known_assessment_duration_hours"
    ]

    columns[2].metric(
        "Assessment Duration",
        "Unknown"
        if duration is None
        else f"{duration:.1f} h",
    )


def render_currency_metrics(
    projection,
    prefix="",
):

    latest = projection["latest_revision"]

    approved = projection[
        "effective_approved_revision"
    ]

    columns = st.columns(3)

    columns[0].metric(
        prefix + "Plan Currency",
        projection["classification"],
    )

    columns[1].metric(
        prefix + "Latest Revision",
        latest["version"]
        if latest else "None",
    )

    columns[2].metric(
        prefix + "Effective Approved Version",
        approved["version"]
        if approved else "None",
    )

    columns = st.columns(3)

    columns[0].metric(
        prefix + "Approval Event-aligned",
        str(
            projection["approval_event_aligned"]
        ),
    )

    columns[1].metric(
        prefix + "Learning Execution Authorized",
        str(
            projection[
                "learning_execution_authorized"
            ]
        ),
    )

    columns[2].metric(
        prefix + "Assessment Execution Authorized",
        str(
            projection[
                "assessment_execution_authorized"
            ]
        ),
    )


def render_review_metrics(result):

    columns = st.columns(3)

    columns[0].metric(
        "Sandbox Review Outcome",
        result["outcome"],
    )

    columns[1].metric(
        "Preflight Authorization",
        result["preflight_authorization"],
    )

    columns[2].metric(
        "Revision Authorization",
        result["revision_authorization"],
    )

    columns = st.columns(3)

    columns[0].metric(
        "Immutable Revision Preserved",
        str(
            result[
                "immutable_revision_content_preserved"
            ]
        ),
    )

    columns[1].metric(
        "Authoritative Database Unchanged",
        str(
            result[
                "authoritative_database_unchanged"
            ]
        ),
    )

    columns[2].metric(
        "Sandbox Removed",
        str(
            result["sandbox_removed"]
        ),
    )

    columns = st.columns(3)

    columns[0].metric(
        "Authoritative Review Persisted",
        str(
            result[
                "authoritative_review_persisted"
            ]
        ),
    )

    columns[1].metric(
        "Historical Receipt Replay",

        (
            "PASS"
            if result["replay_unchanged"]
            else "N/A"
        ),
    )

    columns[2].metric(
        "Denied Attempt State Preservation",

        (
            "PASS"
            if result["denied_attempt_unchanged"]
            else "N/A"
        ),
    )