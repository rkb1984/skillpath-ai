"""Interactive SkillPath AI Pipeline Control Center."""

import json

import streamlit as st

from dashboard.utils.paths import (
    ensure_demo_runs_root,
)

from dashboard.services.pipeline_service import (
    run_pipeline,
)

from dashboard.services.runtime_context import (
    EXPECTED_STAGES,
    load_runtime_context,
)

from dashboard.services.session_manager import (
    activate_context,
    get_active_context,
    get_active_report,
    clear_active_context,
)

from dashboard.components.metrics import (
    render_pipeline_metrics,
    render_monitoring_metrics,
)

from dashboard.components.stage_status import (
    render_stage_status,
)


def render_run_controls() -> None:
    """Render new execution and previous run controls."""

    st.subheader("Pipeline Execution Controls")

    st.caption(
        "Each new execution creates an independent "
        "workspace outside the Git repository."
    )

    col1, col2 = st.columns(2)

    with col1:

        if st.button(
            "Run End-to-End Pipeline",
            type="primary",
            width="stretch",
        ):

            try:

                with st.spinner(
                    "Executing the 13-stage pipeline..."
                ):

                    result = run_pipeline()

                st.session_state[
                    "pipeline_result"
                ] = result

                if result.succeeded:

                    activate_context(
                        result.context,
                        result.report,
                    )

                    st.success(
                        "Pipeline execution completed successfully."
                    )

                else:

                    st.error(
                        result.error
                        or "Pipeline execution failed."
                    )

            except Exception as exc:

                st.error(
                    f"Pipeline launch failed: {exc}"
                )

    with col2:

        if st.button(
            "Clear Active Context",
            width="stretch",
        ):

            clear_active_context()

            st.info(
                "Active context cleared. "
                "Existing artifacts have been retained."
            )

    st.divider()

    root = ensure_demo_runs_root()

    available_runs = sorted(
        [
            path
            for path in root.iterdir()
            if path.is_dir()
            and path.name.startswith("run-")
            and path.resolve().parent == root
            and (
                path / "pipeline-report.json"
            ).is_file()
        ],
        key=lambda path: (
            path / "pipeline-report.json"
        ).stat().st_mtime,
        reverse=True,
    )

    if not available_runs:

        st.info(
            "No previous execution reports are available."
        )

        return

    selected_run = st.selectbox(
        "Previous Pipeline Executions",
        options=available_runs,
        format_func=lambda path: path.name,
    )

    if st.button("Load Selected Execution"):

        try:

            context = load_runtime_context(
                selected_run
            )

            report = json.loads(
                context.report_path.read_text(
                    encoding="utf-8"
                )
            )

            activate_context(
                context,
                report,
            )

            st.session_state[
                "pipeline_result"
            ] = None

            st.success(
                "Previous execution loaded successfully."
            )

        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:

            st.error(
                f"Unable to activate execution: {exc}"
            )


def render_lineage(context) -> None:
    """Display data and feature release provenance."""

    st.subheader("Data Lineage & Provenance")

    st.code(
        f"Bronze Snapshot\n"
        f"{context.bronze_snapshot_id}\n"
        f"        |\n"
        f"        v\n"
        f"Silver Quality Run\n"
        f"{context.quality_run_id}\n"
        f"        |\n"
        f"        v\n"
        f"Storage Release\n"
        f"{context.storage_release_id}\n"
        f"        |\n"
        f"        v\n"
        f"Feature Release\n"
        f"{context.feature_release_id}",
        language="text",
    )

    with st.expander(
        "Detailed Execution Context"
    ):

        st.json(
            context.model_dump(
                mode="json"
            )
        )

        st.caption(
            "Decision cutoff identifies the historical "
            "information boundary, not the execution date."
        )


def render_feature_audit(context) -> None:
    """Display the actual feature-store audit result."""

    st.subheader("Feature Store Integrity")

    audit_path = (
        context.logs_directory
        / "08_feature_audit.stdout"
    )

    if not audit_path.is_file():

        st.warning(
            "Feature audit output is unavailable."
        )

        return

    try:

        audit = json.loads(
            audit_path.read_text(
                encoding="utf-8"
            )
        )

        if (
            audit.get("feature_release_id")
            != context.feature_release_id
        ):

            st.error(
                "Feature audit release does not match "
                "the active context."
            )

            return

    except (OSError, ValueError) as exc:

        st.error(
            f"Unable to read feature audit: {exc}"
        )

        return

    columns = st.columns(4)

    columns[0].metric(
        "Audit Status",
        audit.get("status", "UNKNOWN"),
    )

    columns[1].metric(
        "Feature Families",
        len(audit["families"])
        if "families" in audit
        else "N/A",
    )

    columns[2].metric(
        "Feature Records",
        audit.get("total_records", "N/A"),
    )

    columns[3].metric(
        "Registered Fields",
        audit.get("registered_fields", "N/A"),
    )

    with st.expander("Feature Audit Details"):

        st.json(
            audit.get("families", {})
        )

    st.caption(
        "Displays the audit recorded during execution; "
        "this is not a new integrity verification."
    )


def render_execution_logs(
    run_directory,
) -> None:
    """Display stage-specific execution logs."""

    st.subheader("Execution Logs")

    logs_directory = (
        run_directory / "logs"
    )

    stage = st.selectbox(
        "Select Execution Stage",
        EXPECTED_STAGES,
        key=f"log_stage_{run_directory.name}",
    )

    stdout_path = (
        logs_directory / f"{stage}.stdout"
    )

    stderr_path = (
        logs_directory / f"{stage}.stderr"
    )

    stdout_tab, stderr_tab = st.tabs(
        ["Standard Output", "Standard Error"]
    )

    for tab, path in (
        (stdout_tab, stdout_path),
        (stderr_tab, stderr_path),
    ):

        with tab:

            if not path.is_file():

                st.info(
                    "Log file is unavailable."
                )

                continue

            try:

                content = path.read_text(
                    encoding="utf-8",
                    errors="replace",
                )

                if content.strip():

                    st.code(
                        content,
                        language="text",
                    )

                else:

                    st.info(
                        "The log file is empty."
                    )

            except OSError as exc:

                st.error(
                    f"Unable to read log: {exc}"
                )


def render_failed_attempt() -> None:
    """Display diagnostics without activating a failed run."""

    result = st.session_state.get(
        "pipeline_result"
    )

    if result is None or result.succeeded:

        return

    st.error(
        "The latest pipeline attempt was unsuccessful."
    )

    st.write(
        "Attempt workspace:",
        str(result.run_directory),
    )

    st.write(
        "Return code:",
        result.return_code,
    )

    st.write(
        "Error:",
        result.error,
    )

    if result.report:

        render_stage_status(
            result.report
        )

    with st.expander(
        "Failed Attempt Diagnostics"
    ):

        st.markdown("**Process stdout**")

        st.code(
            result.stdout or "(empty)",
            language="text",
        )

        st.markdown("**Process stderr**")

        st.code(
            result.stderr or "(empty)",
            language="text",
        )


def render() -> None:
    """Render the complete Pipeline Control Center."""

    st.title("Pipeline Control Center")

    st.caption(
        "Execute, inspect and monitor the "
        "SkillPath AI end-to-end data pipeline."
    )

    render_run_controls()

    st.divider()

    render_failed_attempt()

    context = get_active_context()

    report = get_active_report()

    if context is None or report is None:

        st.info(
            "Run a new pipeline or load a successful "
            "previous execution to begin."
        )

        return

    st.success(
        "Active execution: "
        f"{context.run_directory.name}"
    )

    result = st.session_state.get(
        "pipeline_result"
    )

    elapsed = None

    if (
        result is not None
        and result.succeeded
        and result.run_directory
        == context.run_directory
    ):

        elapsed = result.elapsed_seconds

    render_pipeline_metrics(
        report,
        elapsed_seconds=elapsed,
    )

    st.divider()

    render_stage_status(report)

    st.divider()

    render_lineage(context)

    st.divider()

    render_feature_audit(context)

    st.divider()

    render_monitoring_metrics(report)

    st.divider()

    render_execution_logs(
        context.run_directory
    )

    st.divider()

    st.subheader("Export Execution Evidence")

    st.download_button(
        label="Download Pipeline Report",
        data=json.dumps(
            report,
            indent=2,
        ),
        file_name=(
            f"{context.run_directory.name}"
            "-pipeline-report.json"
        ),
        mime="application/json",
    )