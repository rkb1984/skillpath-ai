"""Interactive SkillPath AI Feature Store Explorer."""

import json

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from src.feature_store.unified import StoreError

from dashboard.services.session_manager import (
    get_active_context,
)

from dashboard.services.feature_store_service import (
    load_manifest,
    load_registry,
    load_activation,
    load_canonical_family,
    load_recorded_audit,
    build_feature_inventory,
    compare_feature_record,
    retrieve_feature,
    load_competency_records,
    load_employee_targets,
    explain_competency,
    execute_feature_audit,
)

from dashboard.components.feature_metrics import (
    render_feature_metrics,
)

from dashboard.components.feature_charts import (
    render_inventory_chart,
    render_competency_chart,
    render_target_chart,
)


TAB_NAMES = [
    "Overview",
    "Feature Registry",
    "Feature Explorer",
    "Competency Analysis",
    "Store Comparison",
    "Temporal Controls",
    "Audit & Integrity",
]


def display_value(value):

    """Format scalar and nested feature values."""

    if value is None:

        return "NULL"

    if isinstance(value, (dict, list)):

        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
        )

    return str(value)


def display_frame(rows):

    """Convert nested JSON values for tabular display."""

    frame = pd.DataFrame(rows)

    for column in frame.columns:

        if frame[column].apply(
            lambda value: isinstance(
                value,
                (list, dict),
            )
        ).any():

            frame[column] = frame[column].apply(
                display_value
            )

    return frame


def select_feature_key(
    context,
    family,
    widget_key,
):

    """Select a complete registered feature key."""

    registry = load_registry(context)

    keys = registry[family]["primary_key"]

    rows = load_canonical_family(
        context,
        family,
    )

    options = [
        tuple(row[key] for key in keys)
        for row in rows
    ]

    if not options:

        st.info(
            "No records exist in this feature family."
        )

        return None

    selected = st.selectbox(
        "Feature Record",
        options=options,
        format_func=lambda values: " | ".join(
            f"{key}={value}"
            for key, value in zip(keys, values)
        ),
        key=widget_key,
    )

    return list(selected)

def render_overview(context):

    st.subheader("Feature Release Overview")

    inventory = build_feature_inventory(context)

    audit = load_recorded_audit(context)

    manifest = load_manifest(context)

    render_feature_metrics(
        inventory,
        audit,
    )

    st.divider()

    st.dataframe(
        pd.DataFrame(inventory),
        hide_index=True,
        width="stretch",
    )

    render_inventory_chart(inventory)

    st.subheader("Feature Store Architecture")

    columns = st.columns(3)

    columns[0].info(
        "**Canonical Release**\n\n"
        "Published JSON feature artifacts"
    )

    columns[1].info(
        "**Offline Store**\n\n"
        "Parquet files queried using DuckDB"
    )

    columns[2].info(
        "**Online Store**\n\n"
        "SQLite indexed feature records"
    )

    with st.expander(
        "Feature Engineering Parameters"
    ):

        st.json(
            manifest["metadata"]["parameters"]
        )

    with st.expander(
        "Feature Release Lineage"
    ):

        st.json(
            manifest["metadata"]["lineage"]
        )

    with st.expander(
        "Feature Engineering Versions"
    ):

        st.json(
            manifest["metadata"]["versions"]
        )

def render_registry(context):

    st.subheader("Feature Registry Explorer")

    registry = load_registry(context)

    family = st.selectbox(
        "Registered Feature Family",
        options=sorted(registry),
        key="fs_registry_family",
    )

    definition = registry[family]

    columns = st.columns(3)

    columns[0].metric(
        "Registered Fields",
        len(definition["fields"]),
    )

    columns[1].metric(
        "Primary Key Fields",
        len(definition["primary_key"]),
    )

    columns[2].metric(
        "Nullable Fields",
        sum(
            field.get("nullable") is True
            for field in definition["fields"].values()
        ),
    )

    st.write(
        "**Permitted use:**",
        definition["permitted_use"],
    )

    st.write(
        "**Primary key:**",
        ", ".join(
            definition["primary_key"]
        ),
    )

    st.write(
        "**Temporal context:**",
        definition["temporal_context"],
    )

    st.write(
        "**Source checkpoint:**",
        definition["source_checkpoint"],
    )

    st.code(
        definition["definition_document"],
        language="text",
    )

    rows = []

    for name, metadata in definition["fields"].items():

        rows.append(
            {
                "Field": name,
                "Type Code": metadata["type"],
                "Nullable": metadata["nullable"],
                "Primary Key": (
                    name in definition["primary_key"]
                ),
            }
        )

    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        width="stretch",
    )

    st.caption(
        "Type codes are preserved exactly as "
        "defined by the backend feature registry."
    )

    with st.expander(
        "Complete Registry Definition"
    ):

        st.json(definition)

def render_feature_explorer(context):

    st.subheader("Published Feature Record Explorer")

    st.caption(
        "Administrative inspection of canonical "
        "feature artifacts. This is not an "
        "operational feature-serving request."
    )

    registry = load_registry(context)

    family = st.selectbox(
        "Feature Family",
        options=sorted(registry),
        key="fs_explorer_family",
    )

    rows = load_canonical_family(
        context,
        family,
    )

    definition = registry[family]

    if not rows:

        st.info(
            "No records available for this family."
        )

        return

    selected = rows

    filter_columns = [
        field
        for field in definition["primary_key"]
        if all(
            isinstance(row.get(field), str)
            for row in rows
        )
    ]

    for field in filter_columns:

        values = sorted(
            {
                row[field]
                for row in rows
            }
        )

        chosen = st.multiselect(
            f"Filter by {field}",
            options=values,
            default=values,
            key=f"fs_explorer_{family}_{field}",
        )

        selected = [
            row
            for row in selected
            if row[field] in chosen
        ]

    columns = st.columns(3)

    columns[0].metric(
        "Published Records",
        len(rows),
    )

    columns[1].metric(
        "Filtered Records",
        len(selected),
    )

    columns[2].metric(
        "Registered Fields",
        len(definition["fields"]),
    )

    if not selected:

        st.info(
            "No records match the selected filters."
        )

        return

    frame = display_frame(selected)

    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
    )

    st.download_button(
        "Download Filtered Features",
        data=json.dumps(
            selected,
            indent=2,
        ),
        file_name=f"{family}_features.json",
        mime="application/json",
    )

    options = list(
        range(len(selected))
    )

    index = st.selectbox(
        "Inspect Individual Record",
        options=options,
        format_func=lambda i: " | ".join(
            f"{key}={selected[i][key]}"
            for key in definition["primary_key"]
        ),
        key=f"fs_explorer_record_{family}",
    )

    st.json(
        selected[index]
    )

def render_competency_analysis(context):

    st.subheader("Employee Competency Analysis")

    all_records = load_competency_records(
        context
    )

    employees = sorted(
        {
            row["employee_id"]
            for row in all_records
        }
    )

    if not employees:

        st.info(
            "No employee competency records."
        )

        return

    employee = st.selectbox(
        "Employee",
        options=employees,
        key="fs_competency_employee",
    )

    records = load_competency_records(
        context,
        employee,
    )

    observed_count = sum(
        row["status"] == "OBSERVED"
        for row in records
    )

    unknown_count = sum(
        row["status"] == "UNKNOWN"
        for row in records
    )

    columns = st.columns(4)

    columns[0].metric(
        "Registered Skills",
        len(records),
    )

    columns[1].metric(
        "Observed Skills",
        observed_count,
    )

    columns[2].metric(
        "Unknown Skills",
        unknown_count,
    )

    columns[3].metric(
        "Contributing Evidence",
        sum(
            row["evidence_count"]
            for row in records
        ),
    )

    render_competency_chart(records)

    frame = pd.DataFrame(records)

    st.dataframe(
        frame[
            [
                "skill_id",
                "proficiency",
                "status",
                "evidence_confidence",
                "evidence_count",
                "freshness",
                "latest_evidence_age_days",
            ]
        ],
        hide_index=True,
        width="stretch",
    )

    st.divider()

    st.subheader("Journey Target Comparison")

    targets = load_employee_targets(
        context,
        employee,
    )

    if targets:

        journeys = sorted(
            {
                row["journey_id"]
                for row in targets
            }
        )

        journey = st.selectbox(
            "Employee Journey",
            options=journeys,
            key="fs_competency_journey",
        )

        journey_targets = [
            row
            for row in targets
            if row["journey_id"] == journey
        ]

        render_target_chart(
            journey_targets
        )

        frame = pd.DataFrame(
            journey_targets
        )

        st.dataframe(
            frame[
                [
                    "skill_name",
                    "proficiency",
                    "target_level",
                    "gap",
                    "attainment",
                    "status",
                ]
            ],
            hide_index=True,
            width="stretch",
        )

    else:

        st.info(
            "No published target features are "
            "available for this employee."
        )

    st.divider()

    st.subheader(
        "Evidence-Based Competency Explanation"
    )

    skill = st.selectbox(
        "Select Skill",
        options=sorted(
            row["skill_id"]
            for row in records
        ),
        key="fs_competency_skill",
    )

    explanation = explain_competency(
        context,
        employee,
        skill,
    )

    record = explanation["record"]

    columns = st.columns(3)

    columns[0].metric(
        "Published Proficiency",
        (
            f"{record['proficiency']:.3f}"
            if record["proficiency"] is not None
            else "UNKNOWN"
        ),
    )

    columns[1].metric(
        "Evidence Status",
        record["status"],
    )

    columns[2].metric(
        "Evidence Count",
        record["evidence_count"],
    )

    if record["status"] == "UNKNOWN":

        st.warning(
            "No contributing evidence is available. "
            "Unknown proficiency is not zero proficiency."
        )

        return

    st.latex(
        r"w_i=c_i \times 2^{-a_i/H}"
    )

    st.latex(
        r"P=\frac{\sum_i w_i p_i}{\sum_i w_i}"
    )

    manifest = load_manifest(context)

    half_life = manifest[
        "metadata"
    ]["parameters"]["half_life_days"]

    st.caption(
        f"Evidence half-life: {half_life} days. "
        "Weights combine confidence and recency."
    )

    st.dataframe(
        pd.DataFrame(
            explanation["evidence"]
        ),
        hide_index=True,
        width="stretch",
    )

    columns = st.columns(3)

    columns[0].metric(
        "Total Weight",
        f"{explanation['total_weight']:.6f}",
    )

    columns[1].metric(
        "Weighted Sum",
        f"{explanation['weighted_sum']:.6f}",
    )

    columns[2].metric(
        "Reconstructed Proficiency",
        (
            f"{explanation['reconstructed_proficiency']:.3f}"
        ),
    )

    if explanation["calculation_matches"]:

        st.success(
            "Published proficiency reconciles "
            "with the recorded evidence weights."
        )

    else:

        st.error(
            "Published proficiency does not "
            "reconcile with the reconstruction."
        )

def render_store_comparison(context):

    st.subheader("Cross-Store Feature Comparison")

    st.caption(
        "Retrieve the same published feature through "
        "the existing offline and online backend APIs."
    )

    family = st.selectbox(
        "Feature Family",
        options=["competency"],
        key="fs_comparison_family",
    )

    key_values = select_feature_key(
        context,
        family,
        "fs_comparison_key",
    )

    if key_values is None:

        return

    state_key = (
        "fs_comparison_result",
        str(context.run_directory),
        family,
        tuple(key_values),
    )

    if st.button(
        "Compare Canonical, Offline and Online",
        type="primary",
        key="fs_compare_button",
    ):

        try:

            with st.spinner(
                "Retrieving and verifying features..."
            ):

                result = compare_feature_record(
                    context,
                    family,
                    key_values,
                )

            st.session_state[
                "fs_comparison_result"
            ] = (
                state_key,
                result,
            )

        except Exception as exc:

            st.session_state.pop(
                "fs_comparison_result",
                None,
            )

            st.error(
                f"Feature comparison failed: {exc}"
            )

            return

    saved = st.session_state.get(
        "fs_comparison_result"
    )

    if saved is None or saved[0] != state_key:

        st.info(
            "Select a feature and execute "
            "the cross-store comparison."
        )

        return

    result = saved[1]

    columns = st.columns(3)

    columns[0].metric(
        "Offline Retrieval",
        result["offline_status"],
    )

    columns[1].metric(
        "Online Retrieval",
        result["online_status"],
    )

    columns[2].metric(
        "Record Parity",
        (
            "PASS"
            if result["parity_passed"]
            else "FAIL"
        ),
    )

    canonical = result["canonical"] or {}

    offline = result["offline"] or {}

    online = result["online"] or {}

    fields = sorted(
        set(canonical)
        | set(offline)
        | set(online)
    )

    rows = []

    for field in fields:

        matches = (
            field in canonical
            and field in offline
            and field in online
            and canonical[field] == offline[field]
            and canonical[field] == online[field]
        )

        rows.append(
            {
                "Field": field,

                "Canonical": (
                    display_value(canonical[field])
                    if field in canonical
                    else "MISSING"
                ),

                "Offline": (
                    display_value(offline[field])
                    if field in offline
                    else "MISSING"
                ),

                "Online": (
                    display_value(online[field])
                    if field in online
                    else "MISSING"
                ),

                "Match": matches,
            }
        )

    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        width="stretch",
    )

    if result["parity_passed"]:

        st.success(
            "The complete selected feature record "
            "matches across all three representations."
        )

    else:

        st.error(
            "Cross-store feature parity failed."
        )

    with st.expander(
        "Complete Comparison Evidence"
    ):

        st.json(result)

    st.caption(
        "This comparison verifies one selected feature. "
        "The independent audit verifies the full release."
    )

def render_temporal_controls(context):

    st.subheader("Point-in-Time Feature Retrieval")

    activation = load_activation(context)

    cutoff = datetime.fromisoformat(
        context.decision_cutoff
    )

    activated_at = datetime.fromisoformat(
        activation["activated_at"]
    )

    st.write(
        "**Decision cutoff:**",
        cutoff.isoformat(),
    )

    st.write(
        "**Release activation:**",
        activated_at.isoformat(),
    )

    delay = (
        activated_at - cutoff
    ).total_seconds() / 3600

    st.metric(
        "Activation Delay from Cutoff",
        f"{delay:.2f} hours",
    )

    st.info(
        "A feature release can contain evidence "
        "restricted to an earlier decision cutoff "
        "without having been available at that time."
    )

    key_values = select_feature_key(
        context,
        "competency",
        "fs_temporal_feature",
    )

    if key_values is None:

        return

    mode = st.radio(
        "Retrieval Scenario",
        options=[
            "Explicit Snapshot Replay",
            "Historical - At Decision Cutoff",
            "Historical - After Activation",
            "Custom Historical Timestamp",
        ],
        key="fs_temporal_mode",
    )

    as_of = None

    if mode == "Historical - At Decision Cutoff":

        as_of = cutoff.isoformat()

    elif mode == "Historical - After Activation":

        as_of = (
            activated_at
            + timedelta(seconds=1)
        ).isoformat()

    elif mode == "Custom Historical Timestamp":

        as_of = st.text_input(
            "As-of timestamp (ISO 8601 with timezone)",
            value=activated_at.isoformat(),
            key="fs_custom_as_of",
        )

    if as_of is not None:

        st.code(
            as_of,
            language="text",
        )

    state_key = (
        str(context.run_directory),
        tuple(key_values),
        mode,
        as_of,
    )

    if st.button(
        "Execute Temporal Retrieval",
        type="primary",
        key="fs_temporal_button",
    ):

        try:

            with st.spinner(
                "Checking historical eligibility..."
            ):

                result = retrieve_feature(
                    context,
                    family="competency",
                    key_values=key_values,
                    backend="online",
                    as_of=as_of,
                )

            response = {
                "accepted": True,
                "result": result,
            }

        except StoreError as exc:

            response = {
                "accepted": False,
                "error_code": exc.code,
                "message": str(exc),
            }

        except Exception as exc:

            response = {
                "accepted": False,
                "error_code": "APPLICATION_ERROR",
                "message": str(exc),
            }

        st.session_state[
            "fs_temporal_result"
        ] = (
            state_key,
            response,
        )

    saved = st.session_state.get(
        "fs_temporal_result"
    )

    if saved is None or saved[0] != state_key:

        return

    response = saved[1]

    if response["accepted"]:

        result = response["result"]

        st.success(
            "Feature retrieval accepted."
        )

        columns = st.columns(2)

        columns[0].metric(
            "Retrieval Status",
            result["status"],
        )

        columns[1].metric(
            "Selection Mode",
            result["selection_mode"],
        )

        with st.expander(
            "Retrieved Feature and Lineage"
        ):

            st.json(result)

    else:

        if (
            response["error_code"]
            == "UNAVAILABLE_RELEASE"
        ):

            st.warning(
                "Historical retrieval rejected: "
                "the release is not eligible "
                "at the requested timestamp."
            )

        else:

            st.error(
                "Feature retrieval failed."
            )

        st.json(response)

def render_audit(context):

    st.subheader("Feature Store Integrity Verification")

    recorded = load_recorded_audit(context)

    st.markdown("### Recorded Pipeline Audit")

    columns = st.columns(4)

    columns[0].metric(
        "Recorded Status",
        recorded["status"],
    )

    columns[1].metric(
        "Feature Records",
        recorded["total_records"],
    )

    columns[2].metric(
        "Registered Fields",
        recorded["registered_fields"],
    )

    columns[3].metric(
        "Protected Files",
        recorded["protected_files"],
    )

    rows = [
        {
            "Feature Family": family,
            **details,
        }
        for family, details
        in recorded["families"].items()
    ]

    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        width="stretch",
    )

    st.caption(
        "This audit was captured during the original "
        "pipeline execution."
    )

    st.divider()

    st.markdown("### Fresh Independent Audit")

    state_key = (
        str(context.run_directory),
        context.feature_release_id,
    )

    if st.button(
        "Run Independent Integrity Audit",
        type="primary",
        key="fs_audit_button",
    ):

        try:

            with st.spinner(
                "Verifying the selected feature release..."
            ):

                audit = execute_feature_audit(
                    context
                )

            st.session_state[
                "fs_fresh_audit"
            ] = (
                state_key,
                audit,
            )

        except Exception as exc:

            st.session_state.pop(
                "fs_fresh_audit",
                None,
            )

            st.error(
                f"Independent audit failed: {exc}"
            )

            return

    saved = st.session_state.get(
        "fs_fresh_audit"
    )

    if saved is None or saved[0] != state_key:

        st.info(
            "Execute a new integrity audit "
            "to verify the current physical artifacts."
        )

        return

    audit = saved[1]

    if audit["status"] == "PASS":

        st.success(
            "Fresh independent feature audit: PASS"
        )

    columns = st.columns(4)

    columns[0].metric(
        "Fresh Audit Status",
        audit["status"],
    )

    columns[1].metric(
        "Families Verified",
        len(audit["families"]),
    )

    columns[2].metric(
        "Records Verified",
        audit["total_records"],
    )

    columns[3].metric(
        "Protected Files",
        audit["protected_files"],
    )

    rows = [
        {
            "Feature Family": family,
            **details,
        }
        for family, details
        in audit["families"].items()
    ]

    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        width="stretch",
    )

    with st.expander(
        "Complete Fresh Audit Evidence"
    ):

        st.json(audit)

    st.download_button(
        "Download Fresh Audit Report",
        data=json.dumps(
            audit,
            indent=2,
        ),
        file_name="feature_integrity_audit.json",
        mime="application/json",
    )

def render() -> None:

    st.title("Feature Store Explorer")

    st.caption(
        "Explore published feature values, registry "
        "contracts, competency evidence and feature "
        "store consistency."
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
        "Active feature release: "
        + context.feature_release_id
    )

    try:

        load_manifest(context)

        load_activation(context)

        tabs = st.tabs(TAB_NAMES)

        renderers = [
            render_overview,
            render_registry,
            render_feature_explorer,
            render_competency_analysis,
            render_store_comparison,
            render_temporal_controls,
            render_audit,
        ]

        for tab, renderer in zip(
            tabs,
            renderers,
        ):

            with tab:

                try:

                    renderer(context)

                except (
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                    RuntimeError,
                ) as exc:

                    st.error(
                        f"Feature section failed: {exc}"
                    )

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:

        st.error(
            f"Feature release validation failed: {exc}"
        )
