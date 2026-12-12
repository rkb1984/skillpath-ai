"""SkillPath AI Data Quality and Governance dashboard."""

import pandas as pd
import streamlit as st
from dashboard.services.quality_service import (
    load_bronze_manifest,
    load_quarantined_records,
)

from dashboard.services.session_manager import (
    get_active_context,
)

from dashboard.services.quality_service import (
    load_quality_summary,
    load_dataset_reconciliation,
    load_quarantine_rules,
    load_privacy_redactions,
    load_planning_eligibility,
    load_pending_features,
    load_deferred_records,
    load_selected_versions,
    reconcile_blocked_journeys,
)

from dashboard.components.quality_metrics import (
    render_quality_metrics,
)

from dashboard.components.quality_charts import (
    render_disposition_chart,
    render_dataset_chart,
    render_rule_chart,
)


def render_overview(summary):

    st.subheader("Quality Execution Overview")

    render_quality_metrics(summary)

    render_disposition_chart(summary)

    with st.expander("Quality Execution Metadata"):

        st.json(
            summary.model_dump(
                mode="json"
            )
        )


def render_datasets(context):

    st.subheader("Dataset Quality Explorer")

    rows = load_dataset_reconciliation(context)

    frame = pd.DataFrame(rows)

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Structured Datasets",
        len(frame),
    )

    col2.metric(
        "Datasets with Exceptions",
        int(
            (
                frame["not_accepted_records"] > 0
            ).sum()
        ),
    )

    col3.metric(
        "Excluded Records",
        int(
            frame["not_accepted_records"].sum()
        ),
    )

    exceptions_only = st.checkbox(
        "Show only datasets with excluded records",
        value=False,
        key="dq_exceptions_only",
    )

    selected = frame.copy()

    if exceptions_only:

        selected = selected[
            selected["not_accepted_records"] > 0
        ]

    st.dataframe(
        selected,
        hide_index=True,
        width="stretch",
        column_config={
            "dataset": "Dataset",
            "input_records": "Input",
            "accepted_records": "Accepted",
            "not_accepted_records": "Not Accepted",
            "acceptance_rate": (
                st.column_config.NumberColumn(
                    "Acceptance Rate (%)",
                    format="%.2f",
                )
            ),
        },
    )

    render_dataset_chart(
        selected.to_dict(
            orient="records"
        )
    )

    st.caption(
        "Not accepted includes both quarantined "
        "and deferred structured records."
    )


def render_quality_rules(context, summary):

    st.subheader("Recorded Quality Rule Violations")

    counts = load_quarantine_rules(context)

    columns = st.columns(3)

    columns[0].metric(
        "Quarantined Records",
        summary.quarantined_records,
    )

    columns[1].metric(
        "Rule Occurrences",
        sum(counts.values()),
    )

    columns[2].metric(
        "Distinct Triggered Rules",
        len(counts),
    )

    render_rule_chart(counts)

    frame = pd.DataFrame(
        [
            {
                "Rule ID": rule,
                "Occurrences": count,
            }
            for rule, count in sorted(
                counts.items()
            )
        ],
        columns=[
            "Rule ID",
            "Occurrences",
        ],
    )

    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
    )

    st.info(
        "A single quarantined record may violate "
        "multiple quality rules. Rule occurrences "
        "must not be interpreted as unique records."
    )

    st.caption(
        "This view displays triggered quarantine rules, "
        "not the complete registered quality-rule inventory."
    )


def render_temporal_controls(context):

    st.subheader("Point-in-Time Correctness")

    st.write(
        "Decision cutoff:",
        context.decision_cutoff,
    )

    rows = load_deferred_records(context)

    st.metric(
        "Deferred Structured Records",
        len(rows),
    )

    if rows:

        frame = pd.DataFrame(rows)

        frame["rule_ids"] = frame[
            "rule_ids"
        ].apply(
            lambda values: ", ".join(values)
        )

        st.dataframe(
            frame[
                [
                    "record_id",
                    "source_path",
                    "source_record_number",
                    "rule_ids",
                ]
            ],
            hide_index=True,
            width="stretch",
        )

    else:

        st.success(
            "No deferred records in this execution."
        )

    st.info(
        "Deferred records are excluded from the "
        "current decision inputs."
    )

    st.divider()

    st.subheader("Selected Version Metadata")

    versions = load_selected_versions(context)

    col1, col2 = st.columns(2)

    col1.metric(
        "Selected Job Descriptions",
        len(versions["job_descriptions"]),
    )

    col2.metric(
        "Selected Rubrics",
        len(versions["rubrics"]),
    )

    with st.expander("Job Description Versions"):

        st.dataframe(
            pd.DataFrame(
                versions["job_descriptions"]
            ),
            hide_index=True,
            width="stretch",
        )

    with st.expander("Rubric Versions"):

        st.dataframe(
            pd.DataFrame(
                versions["rubrics"]
            ),
            hide_index=True,
            width="stretch",
        )


def render_privacy_controls(context, summary):

    st.subheader("Privacy and Sanitization")

    redactions = load_privacy_redactions(context)

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Sanitized Documents",
        summary.sanitized_documents,
    )

    col2.metric(
        "Redaction Occurrences",
        sum(redactions.values()),
    )

    col3.metric(
        "Redaction Categories",
        len(redactions),
    )

    frame = pd.DataFrame(
        [
            {
                "Category": category,
                "Occurrences": count,
            }
            for category, count in sorted(
                redactions.items()
            )
        ],
        columns=[
            "Category",
            "Occurrences",
        ],
    )

    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
    )

    st.info(
        "Only privacy-processing metadata is displayed. "
        "Raw source documents and original personal "
        "identifiers are not exposed."
    )

    st.caption(
        "These counts are recorded sanitization evidence, "
        "not a guarantee that every possible form "
        "of personal information was detected."
    )


def render_eligibility(context, summary):

    st.subheader("Journey Planning Eligibility")

    rows = load_planning_eligibility(context)

    frame = pd.DataFrame(rows)

    blocked_count = sum(
        row["planning_status"] == "BLOCKED"
        for row in rows
    )

    ready_count = sum(
        row["planning_status"] == "READY_FOR_REVIEW"
        for row in rows
    )

    columns = st.columns(4)

    columns[0].metric(
        "Total Journeys",
        len(rows),
    )

    columns[1].metric(
        "Ready for Review",
        ready_count,
    )

    columns[2].metric(
        "Blocked Journeys",
        blocked_count,
    )

    columns[3].metric(
        "Quality Pending Review",
        summary.pending_review_records,
    )

    if not frame.empty:

        frame["reason_codes"] = frame[
            "reason_codes"
        ].apply(
            lambda values: ", ".join(values) or "-"
        )

        frame["missing_weeks"] = frame[
            "missing_weeks"
        ].apply(
            lambda values: ", ".join(
                map(str, values)
            ) or "-"
        )

    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
    )

    if reconcile_blocked_journeys(context):

        st.success(
            "Blocked journey restrictions reconcile "
            "between the quality and feature layers."
        )

    st.caption(
        "READY_FOR_REVIEW is not plan approval "
        "or a guarantee of schedule feasibility."
    )

    st.divider()

    st.subheader("Pending Learning Requirements")

    pending = load_pending_features(context)

    st.metric(
        "Review-only Learning Requirements",
        len(pending),
    )

    if pending:

        columns = [
            "requirement_id",
            "journey_id",
            "skill_id",
            "required_level",
            "active_target",
            "review_status",
            "review_only",
            "modifies_active_target",
        ]

        frame = pd.DataFrame(pending)

        st.dataframe(
            frame[columns],
            hide_index=True,
            width="stretch",
        )

        st.success(
            "Pending learning requirements do not "
            "modify active targets."
        )

    else:

        st.info(
            "No pending learning requirements."
        )

    st.caption(
        "Feature-stage pending requirements and "
        "quality-stage pending review records "
        "have different processing scopes."
    )

def render_source_inventory(context):

    st.subheader("Bronze Source Inventory")

    manifest = load_bronze_manifest(context)

    frame = pd.DataFrame(
        manifest["files"]
    )

    columns = st.columns(4)

    columns[0].metric(
        "Source Files",
        manifest["file_count"],
    )

    columns[1].metric(
        "Source Groups",
        len(manifest["source_groups"]),
    )

    columns[2].metric(
        "Source Systems",
        frame["source_system"].nunique()
        if not frame.empty
        else 0,
    )

    columns[3].metric(
        "Total Data Size",
        f"{manifest['total_bytes'] / 1024:.2f} KB",
    )

    st.success(
        "Bronze manifest inventory reconciled."
    )

    st.divider()

    if frame.empty:

        st.info(
            "No registered source files."
        )

        return

    groups = sorted(
        frame["source_group"].unique()
    )

    selected_groups = st.multiselect(
        "Filter by source group",
        options=groups,
        default=groups,
        key="dq_source_groups",
    )

    formats = sorted(
        frame["file_format"].unique()
    )

    selected_formats = st.multiselect(
        "Filter by file format",
        options=formats,
        default=formats,
        key="dq_source_formats",
    )

    selected = frame[
        frame["source_group"].isin(
            selected_groups
        )
        & frame["file_format"].isin(
            selected_formats
        )
    ]

    display_columns = [
        "source_path",
        "source_group",
        "source_system",
        "file_format",
        "source_kind",
        "size_bytes",
    ]

    st.dataframe(
        selected[display_columns],
        hide_index=True,
        width="stretch",
    )

    st.caption(
        f"Showing {len(selected)} of "
        f"{len(frame)} registered files."
    )

    st.subheader("Source Group Distribution")

    group_counts = (
        frame.groupby("source_group")
        .size()
        .rename("Files")
        .reset_index()
    )

    st.bar_chart(
        group_counts,
        x="source_group",
        y="Files",
    )

    with st.expander("Snapshot Metadata"):

        st.json(
            {
                "snapshot_id":
                    manifest["snapshot_id"],

                "created_at":
                    manifest["created_at"],

                "registry_version":
                    manifest["registry_version"],

                "dataset_version":
                    manifest["dataset_version"],
            }
        )

    with st.expander("Recorded File Fingerprints"):

        st.dataframe(
            selected[
                ["source_path", "sha256"]
            ],
            hide_index=True,
            width="stretch",
        )

    st.caption(
        "Displays recorded manifest metadata and "
        "file fingerprints. Raw source content "
        "is not displayed."
    )

def render_quarantine_explorer(context):

    st.subheader("Quarantine Record Explorer")

    rows = load_quarantined_records(context)

    rule_occurrences = sum(
        len(row["rule_ids"])
        for row in rows
    )

    distinct_rules = sorted(
        {
            rule
            for row in rows
            for rule in row["rule_ids"]
        }
    )

    columns = st.columns(3)

    columns[0].metric(
        "Quarantined Records",
        len(rows),
    )

    columns[1].metric(
        "Rule Occurrences",
        rule_occurrences,
    )

    columns[2].metric(
        "Distinct Rules",
        len(distinct_rules),
    )

    st.success(
        "Quarantine records and rule frequencies "
        "reconcile with the quality report."
    )

    if not rows:

        st.success(
            "No quarantined records in this execution."
        )

        return

    datasets = sorted(
        {
            row["source_path"]
            for row in rows
        }
    )

    col1, col2 = st.columns(2)

    with col1:

        selected_datasets = st.multiselect(
            "Filter by source dataset",
            options=datasets,
            default=datasets,
            key="dq_quarantine_datasets",
        )

    with col2:

        selected_rules = st.multiselect(
            "Filter by violated rule",
            options=distinct_rules,
            default=distinct_rules,
            key="dq_quarantine_rules",
        )

    selected = [
        row
        for row in rows
        if row["source_path"] in selected_datasets
        and any(
            rule in selected_rules
            for rule in row["rule_ids"]
        )
    ]

    frame = pd.DataFrame(
        [
            {
                "Record ID":
                    row["record_id"],

                "Source Dataset":
                    row["source_path"],

                "Source Record Number":
                    row["source_record_number"],

                "Violated Rules":
                    ", ".join(row["rule_ids"]),

                "Rule Count":
                    len(row["rule_ids"]),

                "Disposition":
                    row["disposition"],
            }
            for row in selected
        ]
    )

    if frame.empty:

        st.info(
            "No records match the selected filters."
        )

    else:

        st.dataframe(
            frame,
            hide_index=True,
            width="stretch",
        )

        st.download_button(
            label="Download Filtered Quarantine Metadata",
            data=frame.to_csv(index=False),
            file_name="quarantine_metadata.csv",
            mime="text/csv",
        )

    st.caption(
        f"Showing {len(selected)} of "
        f"{len(rows)} quarantined records."
    )

    st.info(
        "Quarantined records are excluded from "
        "accepted Silver data. The dashboard displays "
        "record references and rule identifiers, "
        "not rejected source payloads."
    )

def render() -> None:

    st.title("Data Quality & Governance")

    st.caption(
        "Inspect validated data, quality exceptions, "
        "privacy controls and planning eligibility."
    )

    context = get_active_context()

    if context is None:

        st.warning(
            "No active pipeline execution."
        )

        st.info(
            "Run or load a successful execution "
            "in the Pipeline Control Center."
        )

        return

    st.caption(
        f"Active quality run: {context.quality_run_id}"
    )

    try:

        summary = load_quality_summary(context)

        st.success(
            f"Quality execution: {summary.status} | "
            f"Rules version: {summary.quality_version}"
        )

        tabs = st.tabs(
            [
                "Overview",
                "Source Inventory",
                "Dataset Explorer",
                "Quality Rules",
                "Quarantine Explorer",
                "Temporal Controls",
                "Privacy Controls",
                "Planning Eligibility",
            ]
        )

        with tabs[0]:

            render_overview(summary)

        with tabs[1]:

            render_source_inventory(context)

        with tabs[2]:

            render_datasets(context)

        with tabs[3]:

            render_quality_rules(
                context,
                summary,
            )

        with tabs[4]:

            render_quarantine_explorer(context)

        with tabs[5]:

            render_temporal_controls(context)

        with tabs[6]:

            render_privacy_controls(
                context,
                summary,
            )

        with tabs[7]:

            render_eligibility(
                context,
                summary,
            )

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:

        st.error(
            f"Quality artifact validation failed: {exc}"
        )