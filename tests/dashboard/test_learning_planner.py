"""Employee Learning Planner dashboard tests."""

import os

from pathlib import Path

import pytest

from dashboard.components.learning_charts import (
    build_competency_chart,
    build_prerequisite_chart,
)

from dashboard.components.learning_metrics import (
    format_hours,
    format_percentage,
)

from dashboard.services.runtime_context import (
    load_runtime_context,
)

from dashboard.services.learning_planner_service import (
    execute_backend_preview,
    load_journey_inventory,
    build_gap_records,
    build_prerequisite_graph,
    build_workload_summary,
    build_selection_trace,
    verify_recommendation_replay,
    LearningPlannerError,
)

from dashboard.views.learning_planner import (
    context_identity,
)


@pytest.fixture(scope="module")
def context():

    directory = os.environ.get(
        "DEMO_RUN"
    )

    if not directory:

        pytest.skip(
            "DEMO_RUN is required for "
            "real backend integration tests."
        )

    return load_runtime_context(
        Path(directory)
    )


@pytest.fixture(scope="module")
def previews(context):

    return {
        journey: execute_backend_preview(
            context,
            journey,
        )

        for journey in (
            "J001",
            "J002",
            "J003",
            "J004",
            "J999",
        )
    }


def test_unknown_hours_preserved():

    assert format_hours(None) == "Unknown"


def test_zero_hours_preserved():

    assert format_hours(0) == "0.0 h"


def test_unknown_percentage_preserved():

    assert format_percentage(None) == "Unknown"


def test_zero_percentage_preserved():

    assert format_percentage(0) == "0.0%"


def test_competency_chart_preserves_unknown():

    records = [
        {
            "skill_name": "Observed Zero",
            "current_proficiency": 0.0,
            "target_proficiency": 3,
        },
        {
            "skill_name": "Unknown Skill",
            "current_proficiency": None,
            "target_proficiency": 3,
        },
    ]

    fig = build_competency_chart(
        records
    )

    observed = next(
        trace for trace in fig.data
        if trace.name == "Observed proficiency"
    )

    assert list(observed.x) == [0.0]

    assert list(observed.y) == [
        "Observed Zero"
    ]

    unknown = next(
        trace for trace in fig.data
        if trace.name == "Assessment required"
    )

    assert list(unknown.y) == [
        "Unknown Skill"
    ]


def test_empty_prerequisite_chart():

    fig = build_prerequisite_chart(
        {
            "nodes": [],
            "edges": [],
        }
    )

    assert len(fig.data) == 0


def test_journey_inventory(context):

    inventory = load_journey_inventory(
        context
    )

    assert len(inventory) == 4

    blocked = next(
        row for row in inventory
        if row["journey_id"] == "J004"
    )

    assert blocked["planning_status"] == "BLOCKED"

    assert set(blocked["reason_codes"]) == {
        "INVALID_JOURNEY",
        "NO_APPROVED_EVIDENCE",
    }


@pytest.mark.parametrize(
    "journey,modules,hours,capacity,edges,iterations",
    [
        ("J001", 5, 24, 96, 2, 3),
        ("J002", 4, 20, 72, 0, 4),
        ("J003", 10, 46, 36, 10, 1),
    ],
)
def test_actionable_learning_previews(
    previews,
    journey,
    modules,
    hours,
    capacity,
    edges,
    iterations,
):

    preview = previews[journey]

    decision = preview[
        "recommendation"
    ]["decision"]

    workload = build_workload_summary(
        preview
    )

    graph = build_prerequisite_graph(
        preview
    )

    trace = build_selection_trace(
        preview
    )

    assert decision["status"] == "OK"

    assert decision["coverage_ratio"] == 1.0

    assert len(graph["nodes"]) == modules

    assert len(graph["edges"]) == edges

    assert len(trace) == iterations

    assert workload["learning_hours"] == hours

    assert (
        workload["baseline_capacity_hours"]
        == capacity
    )

    assert workload["reference_matches"]

    assert (
        workload["assessment_duration_hours"]
        is None
    )

    assert (
        workload["schedule_feasibility"]
        == "NOT_EVALUATED"
    )


def test_j003_zero_and_unknown(previews):

    records = {
        row["skill_id"]: row

        for row in build_gap_records(
            previews["J003"]
        )
    }

    assert (
        records["SK008"]["current_proficiency"]
        is None
    )

    assert (
        records["SK008"]["development_action"]
        == "ASSESS"
    )

    for skill in (
        "SK011",
        "SK012",
    ):

        assert (
            records[skill]["current_proficiency"]
            == 0.0
        )

        assert (
            records[skill]["development_action"]
            == "DEVELOP"
        )


def test_j003_prerequisite_chart(previews):

    graph = build_prerequisite_graph(
        previews["J003"]
    )

    figure = build_prerequisite_chart(
        graph
    )

    assert len(
        figure.layout.annotations
    ) == 10

    assert max(
        node["depth"]
        for node in graph["nodes"]
    ) == 4


def test_j003_capacity_shortfall(previews):

    workload = build_workload_summary(
        previews["J003"]
    )

    assert workload[
        "aggregate_slack_hours"
    ] == -10

    assert workload[
        "aggregate_capacity_status"
    ] == "INSUFFICIENT_AGGREGATE"


@pytest.mark.parametrize(
    "journey,status",
    [
        ("J004", "BLOCKED"),
        ("J999", "NOT_FOUND"),
    ],
)
def test_ineligible_journeys(
    previews,
    journey,
    status,
):

    preview = previews[journey]

    assert (
        preview["planning_input"]["status"]
        == status
    )

    assert preview[
        "planning_input"
    ]["rows"] == {}

    assert preview[
        "recommendation"
    ]["decision"]["selected_modules"] == []

    with pytest.raises(
        LearningPlannerError
    ):

        build_workload_summary(
            preview
        )


def test_context_identity(context):

    first = context_identity(
        context,
        "J001",
        "online",
    )

    second = context_identity(
        context,
        "J002",
        "online",
    )

    third = context_identity(
        context,
        "J001",
        "offline",
    )

    assert first != second

    assert first != third


def test_cross_store_decision_parity(
    context,
    previews,
):

    online = previews["J003"]

    offline = execute_backend_preview(
        context,
        "J003",
        backend="offline",
    )

    assert (
        online["recommendation"]["decision"]
        == offline["recommendation"]["decision"]
    )

    assert (
        online["evaluation"]["evaluation"]
        == offline["evaluation"]["evaluation"]
    )


def test_deterministic_read_only_replay(context):

    result = verify_recommendation_replay(
        context,
        "J001",
    )

    assert result["identical_replay"]

    assert result[
        "operational_database_unchanged"
    ]

    assert result["passed"]