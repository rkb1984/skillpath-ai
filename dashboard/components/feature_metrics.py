"""Reusable Feature Store dashboard metrics."""

import streamlit as st


def render_feature_metrics(
    inventory: list[dict],
    audit: dict,
) -> None:

    columns = st.columns(4)

    columns[0].metric(
        "Feature Families",
        len(inventory),
    )

    columns[1].metric(
        "Canonical Records",
        sum(
            row["canonical_records"]
            for row in inventory
        ),
    )

    columns[2].metric(
        "Registered Fields",
        sum(
            row["registered_fields"]
            for row in inventory
        ),
    )

    columns[3].metric(
        "Recorded Audit",
        audit["status"],
    )

    columns = st.columns(4)

    columns[0].metric(
        "Offline Records",
        sum(
            row["offline_records"]
            for row in inventory
        ),
    )

    columns[1].metric(
        "Online Records",
        sum(
            row["online_records"]
            for row in inventory
        ),
    )

    columns[2].metric(
        "Protected Files",
        audit["protected_files"],
    )

    columns[3].metric(
        "Families Passed",
        sum(
            row["recorded_audit"] == "PASS"
            for row in inventory
        ),
    )

    st.caption(
        "Offline and online inventory counts originate "
        "from materialization metadata. Full physical "
        "consistency is verified by the backend audit."
    )