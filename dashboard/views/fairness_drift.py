"""Fairness & Drift page.

Fairness: shows that shift pattern and approved leave do not change what
someone is recommended (counterfactual re-runs), and compares cohort
outcomes against the four-fifths band.

Drift: runs the continual-learning triggers (feature release drift, JD and
promotion-bar changes, new tech stacks, schedule slippage, stale evidence)
over the active run, optionally with the what-if scenario layered on top.
"""

import pandas as pd
import streamlit as st

from dashboard.services.fairness_drift_service import (
    SCENARIO_PATH,
    build_drift,
    build_fairness,
    other_releases,
)
from dashboard.services.session_manager import (
    get_active_context,
    get_viewer,
)
from src.governance.access_policy import RESTRICTED, can_view

TAB_NAMES = ["Fairness parity", "Drift & triggers"]


def render_fairness(context, viewer):
    report = build_fairness(context)
    summary = report["summary"]

    columns = st.columns(4)
    columns[0].metric(
        "Counterfactual checks passed",
        f"{summary['counterfactual_passed']} / {summary['counterfactual_checks']}",
    )
    columns[1].metric(
        "Protected fields in planning input",
        len(summary["protected_fields_in_planning_input"]),
    )
    columns[2].metric(
        "Decision & scheduling parity",
        "in band" if summary["decision_and_scheduling_metrics_in_band"] else "out of band",
    )
    columns[3].metric("Overall", "fair" if summary["fair"] else "needs review")

    st.caption(
        "Shift type and leave reasons never reach the recommender, and "
        "changing someone's weekly hours leaves their recommended modules, "
        "order, hours and coverage untouched. Only the schedule moves."
    )

    st.subheader("Counterfactual re-runs")
    checks = [c for item in report["counterfactuals"] for c in item["checks"]]
    st.dataframe(pd.DataFrame(checks), hide_index=True, width="stretch")

    st.subheader("Cohort parity (four-fifths band 0.8 - 1.25)")
    parity = [p for p in report["parity"] if "metric" in p]
    st.dataframe(
        pd.DataFrame([
            {
                "Cohort split": p["attribute"],
                "Metric": p["metric"],
                "Kind": p["kind"],
                "Cohort means": ", ".join(f"{k}: {v}" for k, v in p["cohort_means"].items()),
                "Sizes": ", ".join(f"{k}: {v}" for k, v in p["cohort_sizes"].items()),
                "Ratio": p["parity_ratio"],
                "Verdict": p["verdict"],
            }
            for p in parity
        ]),
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "Decision and scheduling metrics must sit in the band. Raw allocation "
        "after events can fall outside it when someone simply has fewer hours. "
        "That is flagged to the manager as a workload issue, never scored "
        "against the employee. Cohorts under 10 people are too small to call "
        "bias, so they go to human review."
    )

    st.subheader("Per-journey inputs")
    rows = []
    for row in report["outcomes"]:
        shown = dict(row)
        # The leave flag is calendar detail: used for the cohort maths, but
        # only the employee may see it against their name.
        if not can_view(viewer, "CALENDAR_DETAILS", row["employee_id"]):
            shown["approved_leave"] = RESTRICTED
        rows.append(shown)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def render_drift(context):
    releases = other_releases(context)
    labels = ["(don't compare)"] + [r["run"] for r in releases]
    choice = st.selectbox(
        "Compare this run's feature release with",
        options=range(len(labels)),
        format_func=lambda i: labels[i],
        help="Pick another pipeline run from the same folder to check feature drift.",
    )
    scenario = st.checkbox(
        "Layer the what-if scenario on top (new JD versions and a PoC brief)",
        help=f"Reads {SCENARIO_PATH.relative_to(SCENARIO_PATH.parents[2])}; "
        "the assignment cases are not changed.",
    )

    baseline = releases[choice - 1]["path"] if choice else None
    report = build_drift(context, baseline_release=baseline, scenario=scenario)
    triggers = report["triggers"]

    columns = st.columns(4)
    columns[0].metric("Open triggers", len(triggers))
    columns[1].metric("Alerts", sum(t["severity"] == "alert" for t in triggers))
    columns[2].metric(
        "Slipped journeys",
        f"{len(report['slippage']['slipped_journeys'])}",
    )
    columns[3].metric("Stale evidence share", f"{report['freshness']['stale_share']:.0%}")

    if triggers:
        st.dataframe(
            pd.DataFrame([
                {
                    "Type": t["type"],
                    "Subject": t["subject"],
                    "Detail": t["detail"],
                    "Severity": t["severity"],
                    "Journeys": ", ".join(t["affected_journeys"]),
                    "Owner": t["owner"],
                    "Action": t["action"],
                }
                for t in triggers
            ]),
            hide_index=True,
            width="stretch",
        )
    else:
        st.success("No drift triggers for this run.")

    release = report["release_comparison"]
    if release:
        st.subheader("Feature release comparison")
        st.caption(
            f"{release['families_compared']} families, "
            f"{release['affected_records']} affected records."
        )
        st.dataframe(
            pd.DataFrame(release["families"]).drop(columns=["changed_fields"]),
            hide_index=True,
            width="stretch",
        )

    st.caption(
        "Triggers never change a plan on their own. Each one names an owner "
        "and an action. A new release is published and the cases replayed "
        "only after someone approves it. Thresholds: config/drift_triggers.yaml."
    )


def render():
    st.title("Fairness & Drift")

    context = get_active_context()
    if context is None:
        st.info("Activate a pipeline run first (Pipeline Control Center).")
        return

    viewer = get_viewer()
    fairness_tab, drift_tab = st.tabs(TAB_NAMES)
    with fairness_tab:
        render_fairness(context, viewer)
    with drift_tab:
        render_drift(context)
