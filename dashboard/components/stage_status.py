"""Pipeline execution stage visualization."""

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.services.runtime_context import EXPECTED_STAGES


STAGE_LABELS = {
    "00_isolation": "Workspace Isolation",
    "01_ingestion": "Data Ingestion",
    "02_quality": "Data Quality",
    "03_storage": "Storage Materialization",
    "04_features": "Feature Engineering",
    "05_offline_store": "Offline Feature Store",
    "06_online_store": "Online Feature Store",
    "07_activation": "Feature Activation",
    "08_feature_audit": "Feature Audit",
    "09_learning_planning": "Learning Planning",
    "10_event_delivery": "Event Delivery",
    "11_event_replay": "Event Replay",
    "12_monitoring": "Monitoring",
}


def build_stage_dataframe(
    report: dict,
) -> pd.DataFrame:
    """Convert structured stage results into tabular form."""

    rows = []

    for stage in report.get("stages", []):

        stage_id = stage["stage"]

        rows.append(
            {
                "Stage ID": stage_id,
                "Stage": STAGE_LABELS.get(
                    stage_id,
                    stage_id,
                ),
                "Status": stage.get(
                    "status",
                    "UNKNOWN",
                ),
                "Duration (seconds)": stage.get(
                    "duration_seconds"
                ),
                "Return Code": stage.get(
                    "return_code"
                ),
            }
        )

    return pd.DataFrame(
        rows,
        columns=[
            "Stage ID",
            "Stage",
            "Status",
            "Duration (seconds)",
            "Return Code",
        ],
    )


def render_stage_status(
    report: dict,
) -> None:
    """Render execution progress, table and duration chart."""

    st.subheader("Pipeline Execution Stages")

    frame = build_stage_dataframe(report)

    if frame.empty:

        st.info(
            "No stage execution results are available."
        )

        return

    completed = int(
        (frame["Status"] == "SUCCESS").sum()
    )

    expected = len(EXPECTED_STAGES)

    st.progress(
        min(completed / expected, 1.0)
    )

    st.caption(
        f"{completed} of {expected} stages "
        "completed successfully."
    )

    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        column_config={
            "Duration (seconds)": (
                st.column_config.NumberColumn(
                    format="%.3f"
                )
            )
        },
    )

    st.subheader("Stage Execution Performance")

    chart_frame = frame.dropna(
        subset=["Duration (seconds)"]
    )

    if chart_frame.empty:

        st.info(
            "Stage duration data is unavailable."
        )

        return

    figure = px.bar(
        chart_frame,
        x="Duration (seconds)",
        y="Stage",
        color="Status",
        orientation="h",
        text_auto=".2f",
        color_discrete_map={
            "SUCCESS": "#16A34A",
            "FAILED": "#DC2626",
            "RUNNING": "#2563EB",
            "UNKNOWN": "#64748B",
        },
        title="Execution Time by Pipeline Stage",
    )

    figure.update_yaxes(
        autorange="reversed"
    )

    figure.update_layout(
        height=500,
        showlegend=True,
        margin=dict(
            l=20,
            r=20,
            t=60,
            b=20,
        ),
    )

    st.plotly_chart(
        figure,
        width="stretch",
    )