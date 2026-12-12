"""Learning Schedule dashboard unit and integration tests."""

import os

from copy import deepcopy
from pathlib import Path

import pytest

from dashboard.services.runtime_context import (
    load_runtime_context,
)

from dashboard.services.learning_schedule_service import (
    LearningScheduleError,
    execute_schedule_preview,
    select_journey_schedule,
    build_weekly_records,
    build_module_records,
    build_timeline_records,
    build_schedule_summary,
    build_batch_summary,
    reconcile_schedule,
    compare_persisted_baseline,
    verify_schedule_replay,
)

from dashboard.components.schedule_charts import (
    build_weekly_capacity_chart,
    build_allocation_heatmap,
)

from dashboard.views.learning_schedule import (
    context_identity,
)


@pytest.fixture(scope="module")
def context():

    directory = os.environ.get("DEMO_RUN")

    if not directory:

        pytest.skip(
            "DEMO_RUN is required for "
            "schedule integration tests."
        )

    return load_runtime_context(
        Path(directory)
    )


@pytest.fixture(scope="module")
def payload(context):

    return execute_schedule_preview(
        context,
        backend="online",
    )


@pytest.mark.parametrize(
    "journey,required,allocated,shortage,capacity,feasibility",
    [
        ("J001", 24, 24, 0, 96, "UNKNOWN"),
        ("J002", 20, 20, 0, 72, "UNKNOWN"),
        ("J003", 46, 36, 10, 36, "INFEASIBLE"),
    ],
)
def test_schedule_summary(
    payload,
    journey,
    required,
    allocated,
    shortage,
    capacity,
    feasibility,
):

    entry = select_journey_schedule(
        payload,
        journey,
    )

    summary = build_schedule_summary(
        entry
    )

    assert summary["required_hours"] == required

    assert summary["allocated_hours"] == allocated

    assert summary["unallocated_hours"] == shortage

    assert summary["capacity_hours"] == capacity

    assert summary["full_feasibility"] == feasibility

    assert summary["conditional_only"] is True

    assert summary["capacity_reserved"] is False

    reconciliation = reconcile_schedule(
        entry
    )

    assert reconciliation[
        "journey_conservation"
    ] == "PASS"


def test_heatmap_preserves_unallocated_modules(
    payload,
):

    entry = select_journey_schedule(
        payload,
        "J003",
    )

    modules = build_module_records(entry)

    weeks = build_weekly_records(entry)

    timeline = build_timeline_records(entry)

    figure = build_allocation_heatmap(
        modules,
        weeks,
        timeline,
    )

    trace = figure.data[0]

    assert len(trace.y) == 10

    assert len(trace.x) == 6

    index = {
        module["module_id"]: i
        for i, module in enumerate(modules)
    }

    assert sum(
        trace.z[index["M016"]]
    ) == 0

    assert sum(
        trace.z[index["M017"]]
    ) == 0

    assert sum(
        trace.z[index["M014"]]
    ) == 4

    assert sum(
        sum(row)
        for row in trace.z
    ) == 36


def test_portfolio_conservation(payload):

    result = build_batch_summary(
        payload
    )

    assert result["required_hours"] == 90

    assert result["allocated_hours"] == 80

    assert result["unallocated_hours"] == 10

    assert result["capacity_hours"] == 204

    assert result["unused_capacity_hours"] == 124

    assert result["unknown_effort_count"] == 22

    assert result["infeasible_journeys"] == 1

    assert result["unknown_feasibility_journeys"] == 2

    assert result["feasible_journeys"] == 0


def test_j003_shortage_decomposition(payload):

    entry = select_journey_schedule(
        payload,
        "J003",
    )

    shortages = {
        row["module_id"]: row["unallocated_hours"]

        for row in build_module_records(entry)

        if row["unallocated_hours"] > 0
    }

    assert shortages == {
        "M014": 2,
        "M016": 4,
        "M017": 4,
    }


def test_persisted_baseline_parity(
    context,
    payload,
):

    results = compare_persisted_baseline(
        context,
        payload,
    )

    assert len(results) == 3

    assert all(
        row["passed"]
        for row in results
    )

    assert all(
        row["batch_scope_matches"]
        for row in results
    )

    assert all(
        row["revision_version"] == 1
        for row in results
    )


def test_deterministic_schedule_replay(context):

    result = verify_schedule_replay(
        context
    )

    assert result["identical_replay"]

    assert result[
        "operational_database_unchanged"
    ]

    assert result["passed"]


def test_cross_store_schedule_parity(
    context,
    payload,
):

    offline = execute_schedule_preview(
        context,
        backend="offline",
    )

    assert (
        payload["journey_ids"]
        == offline["journey_ids"]
    )

    for journey in payload["journey_ids"]:

        first = select_journey_schedule(
            payload,
            journey,
        )["draft"]

        second = select_journey_schedule(
            offline,
            journey,
        )["draft"]

        assert (
            first["schedule"]
            == second["schedule"]
        )

        assert (
            first["schedule_sha256"]
            == second["schedule_sha256"]
        )


def test_batch_context_identity(context):

    journeys = ["J001", "J002", "J003"]

    online = context_identity(
        context,
        "online",
        journeys,
    )

    offline = context_identity(
        context,
        "offline",
        journeys,
    )

    smaller_batch = context_identity(
        context,
        "online",
        ["J001", "J002"],
    )

    assert online != offline

    assert online != smaller_batch


def test_empty_allocation_heatmap():

    figure = build_allocation_heatmap(
        [],
        [],
        [],
    )

    assert len(figure.data) == 0


def test_zero_capacity_chart():

    records = [
        {
            "week_start": "2026-12-07",
            "capacity_hours": 0,
            "allocated_hours": 0,
            "unused_hours": 0,
        }
    ]

    figure = build_weekly_capacity_chart(
        records
    )

    assert len(figure.data) == 3

    assert list(
        figure.data[0].y
    ) == [0]

    assert list(
        figure.data[1].y
    ) == [0]


def test_tampered_allocation_rejected(payload):

    entry = deepcopy(
        select_journey_schedule(
            payload,
            "J003",
        )
    )

    entry["draft"]["schedule"][
        "allocations"
    ][0]["minutes"] += 60

    with pytest.raises(
        LearningScheduleError
    ):

        reconcile_schedule(entry)