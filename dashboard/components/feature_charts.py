"""Interactive feature store visualizations."""

import pandas as pd
import plotly.express as px
import streamlit as st


def render_inventory_chart(
    inventory: list[dict],
) -> None:

    frame = pd.DataFrame(inventory)

    if frame.empty:

        st.info("No feature inventory available.")

        return

    figure = px.bar(
        frame,
        x="canonical_records",
        y="family",
        orientation="h",
        text="canonical_records",
        title="Published Records by Feature Family",
        labels={
            "family": "Feature Family",
            "canonical_records": "Records",
        },
        color_discrete_sequence=["#2563EB"],
    )

    figure.update_yaxes(
        autorange="reversed"
    )

    figure.update_layout(
        height=450,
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


def render_competency_chart(
    records: list[dict],
) -> None:

    observed = [
        row
        for row in records
        if row["proficiency"] is not None
    ]

    if not observed:

        st.info(
            "No observed proficiency values "
            "are available for this employee."
        )

        return

    frame = pd.DataFrame(observed)

    figure = px.bar(
        frame,
        x="skill_id",
        y="proficiency",
        color="evidence_confidence",
        title="Observed Employee Proficiency",
        hover_data=[
            "evidence_count",
            "freshness",
        ],
        labels={
            "skill_id": "Skill",
            "proficiency": "Proficiency",
            "evidence_confidence": "Confidence",
        },
    )

    figure.update_yaxes(
        range=[0, 5]
    )

    st.plotly_chart(
        figure,
        width="stretch",
    )

    st.caption(
        "Unknown competency values are excluded "
        "from the proficiency chart, not converted "
        "to zero."
    )


def render_target_chart(
    records: list[dict],
) -> None:

    if not records:

        st.info(
            "No target features are available."
        )

        return

    frame = pd.DataFrame(records)

    frame = frame.rename(
        columns={
            "proficiency": "Current",
            "target_level": "Target",
        }
    )

    figure = px.bar(
        frame,
        x="skill_name",
        y=["Current", "Target"],
        barmode="group",
        title="Current Proficiency versus Target",
        color_discrete_map={
            "Current": "#2563EB",
            "Target": "#16A34A",
        },
        labels={
            "skill_name": "Skill",
            "value": "Proficiency Level",
            "variable": "Feature",
        },
    )

    figure.update_yaxes(
        range=[0, 5]
    )

    st.plotly_chart(
        figure,
        width="stretch",
    )

    st.caption(
        "An absent Current bar indicates unknown "
        "proficiency when the published value is null. "
        "Consult the feature table for its status."
    )