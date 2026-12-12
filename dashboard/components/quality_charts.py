"""Interactive data quality visualizations."""

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.services.quality_service import (
    QualitySummary,
)


QUALITY_COLORS = {
    "Accepted": "#16A34A",
    "Quarantined": "#DC2626",
    "Deferred": "#D97706",
    "Not Accepted": "#DC2626",
}


def render_disposition_chart(
    summary: QualitySummary,
) -> None:

    frame = pd.DataFrame(
        {
            "Disposition": [
                "Accepted",
                "Quarantined",
                "Deferred",
            ],
            "Records": [
                summary.accepted_records,
                summary.quarantined_records,
                summary.deferred_records,
            ],
        }
    )

    if summary.input_records == 0:

        st.info(
            "No input records are available."
        )

        return

    figure = px.pie(
        frame,
        names="Disposition",
        values="Records",
        hole=0.55,
        color="Disposition",
        color_discrete_map=QUALITY_COLORS,
        title="Structured Record Disposition",
    )

    figure.update_traces(
        textposition="outside",
        textinfo="label+percent",
    )

    figure.update_layout(
        height=350,
        margin=dict(
            l=25,
            r=25,
            t=60,
            b=25,
        ),
        legend_title_text="",
    )

    st.plotly_chart(
        figure,
        width="stretch",
    )


def render_dataset_chart(
    rows: list[dict],
) -> None:

    frame = pd.DataFrame(rows)

    if frame.empty:

        st.info(
            "No dataset reconciliation is available."
        )

        return

    chart_frame = frame.rename(
        columns={
            "accepted_records": "Accepted",
            "not_accepted_records": "Not Accepted",
        }
    )

    figure = px.bar(
        chart_frame,
        x=["Accepted", "Not Accepted"],
        y="dataset",
        orientation="h",
        color_discrete_map=QUALITY_COLORS,
        title="Accepted and Excluded Records by Dataset",
        labels={
            "value": "Records",
            "dataset": "Dataset",
            "variable": "Disposition",
        },
    )

    figure.update_layout(
        barmode="stack",
        height=550,
        margin=dict(
            l=20,
            r=20,
            t=60,
            b=20,
        ),
    )

    figure.update_yaxes(
        autorange="reversed"
    )

    st.plotly_chart(
        figure,
        width="stretch",
    )


def render_rule_chart(
    rule_counts: dict,
) -> None:

    frame = pd.DataFrame(
        [
            {
                "Rule ID": rule_id,
                "Occurrences": count,
            }
            for rule_id, count in rule_counts.items()
        ]
    )

    if frame.empty:

        st.info(
            "No quarantine rule occurrences recorded."
        )

        return

    frame = frame.sort_values(
        ["Occurrences", "Rule ID"],
        ascending=[False, True],
    )

    figure = px.bar(
        frame,
        x="Rule ID",
        y="Occurrences",
        text="Occurrences",
        title="Triggered Quarantine Rules",
        color_discrete_sequence=["#DC2626"],
    )

    figure.update_layout(
        height=320,
        yaxis=dict(
            dtick=1,
        ),
    )

    st.plotly_chart(
        figure,
        width="stretch",
    )