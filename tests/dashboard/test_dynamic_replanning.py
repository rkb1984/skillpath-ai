"""Tests for governed operational replanning dashboard."""

import os

from copy import deepcopy
from pathlib import Path

import pytest

from dashboard.services.runtime_context import (
    load_runtime_context,
)

from dashboard.services.replanning_service import (
    ReplanningError,
    database_fingerprint,
    load_replanning_cases,
    select_replanning_case,
    build_impact_summary,
    build_portfolio_impact,
    build_schedule_comparison,
    build_module_impact_records,
    reconcile_replanning_case,
)

from dashboard.services.replanning_simulation_service import (
    replay_existing_event,
    inspect_governed_currency,
    simulate_capacity_change,
)

from dashboard.components.replanning_charts import (
    build_comparison_heatmap,
    build_capacity_waterfall,
)

from dashboard.services.simulation_workspace_service import (
    isolated_operational_database,
    count_database_records,
)


@pytest.fixture(scope="module")
def context():

    directory = os.environ.get(
        "DEMO_RUN"
    )

    if not directory:

        pytest.skip(
            "DEMO_RUN required for integration tests."
        )

    return load_runtime_context(
        Path(directory)
    )


@pytest.fixture(scope="module")
def cases(context):

    return load_replanning_cases(
        context
    )


@pytest.mark.parametrize(
    "journey,capacity,eligible,allocated,shortage",
    [
        ("J001", 84, 76, 24, 0),
        ("J002", 60, 48, 20, 0),
        ("J003", 27, 21, 21, 25),
    ],
)
def test_replanning_impact(
    cases,
    journey,
    capacity,
    eligible,
    allocated,
    shortage,
):

    case = select_replanning_case(
        cases,
        journey,
    )

    result = build_impact_summary(
        case
    )

    assert result["revised_capacity_hours"] == capacity

    assert result["eligible_capacity_hours"] == eligible

    assert result["after_allocated_hours"] == allocated

    assert result["after_unallocated_hours"] == shortage


def test_portfolio_impact(cases):

    result = build_portfolio_impact(
        cases
    )

    assert result["required_hours"] == 90

    assert result["original_capacity_hours"] == 204

    assert result["revised_capacity_hours"] == 171

    assert result["eligible_capacity_hours"] == 145

    assert result["after_allocated_hours"] == 65

    assert result["after_unallocated_hours"] == 25


def test_j003_shortage_decomposition(cases):

    case = select_replanning_case(
        cases,
        "J003",
    )

    rows = build_module_impact_records(
        case
    )

    additional_shortages = {
        row["module_id"]:
            row["shortage_delta_hours"]

        for row in rows

        if row["shortage_delta_hours"] > 0
    }

    assert additional_shortages == {
        "M012": 3,
        "M013": 4,
        "M015": 4,
        "M014": 4,
    }


def test_j002_timing_impact(cases):

    case = select_replanning_case(
        cases,
        "J002",
    )

    result = build_impact_summary(
        case
    )

    assert result["allocation_delta_hours"] == 0

    assert result[
        "completion_anchor_change"
    ]["delta_days"] == 28


@pytest.mark.parametrize(
    "mode,total",
    [
        ("before", 36),
        ("after", 21),
        ("delta", -15),
    ],
)
def test_comparison_heatmaps(
    cases,
    mode,
    total,
):

    case = select_replanning_case(
        cases,
        "J003",
    )

    rows = build_schedule_comparison(
        case
    )

    figure = build_comparison_heatmap(
        rows,
        mode,
    )

    trace = figure.data[0]

    assert len(trace.x) == 6

    assert len(trace.y) == 10

    assert sum(
        sum(row)
        for row in trace.z
    ) == total


def test_waterfall(cases):

    case = select_replanning_case(
        cases,
        "J003",
    )

    figure = build_capacity_waterfall(
        build_impact_summary(case)
    )

    assert list(
        figure.data[0].y
    ) == [
        36,
        -9,
        0,
        -6,
        0,
    ]


def test_tampered_replan_rejected(cases):

    case = deepcopy(
        select_replanning_case(
            cases,
            "J003",
        )
    )

    case["bundle"]["replan"][
        "unallocated_minutes"
    ] += 60

    with pytest.raises(
        ReplanningError
    ):

        reconcile_replanning_case(case)


def test_duplicate_portfolio_rejected(cases):

    with pytest.raises(
        ReplanningError
    ):

        build_portfolio_impact(
            cases + [cases[0]]
        )


def test_sandbox_cleanup(context):

    before = database_fingerprint(
        context
    )

    with isolated_operational_database(
        context
    ) as sandbox:

        counts = count_database_records(
            sandbox
        )

        assert counts["plan_revisions"] == 6

    assert not sandbox.exists()

    assert database_fingerprint(
        context
    ) == before


def test_sandbox_cleanup_on_exception(context):

    before = database_fingerprint(
        context
    )

    with pytest.raises(RuntimeError):

        with isolated_operational_database(
            context
        ) as sandbox:

            raise RuntimeError(
                "Synthetic failure"
            )

    assert not sandbox.exists()

    assert database_fingerprint(
        context
    ) == before


@pytest.mark.parametrize(
    "event_id",
    ["EVT001", "EVT002", "EVT003"],
)
def test_isolated_replay(
    context,
    event_id,
):

    result = replay_existing_event(
        context,
        event_id,
    )

    assert result["passed"]

    assert result["new_revisions"] == 0

    assert result["new_requests"] == 0

    assert result["sandbox_removed"]

    assert result["automatic_approval"] is False


@pytest.mark.parametrize(
    "journey,classification",
    [
        ("J001", "APPROVED_EVENT_OUTDATED"),
        ("J002", "APPROVED_EVENT_OUTDATED"),
        ("J003", "NO_APPROVED_PLAN"),
    ],
)
def test_governed_currency(
    context,
    journey,
    classification,
):

    result = inspect_governed_currency(
        context,
        journey,
    )

    projection = result["projection"]

    assert projection["classification"] == classification

    assert projection[
        "learning_execution_authorized"
    ] is False

    assert projection[
        "assessment_execution_authorized"
    ] is False

    assert result["sandbox_removed"]


@pytest.mark.parametrize(
    "capacity,allocated,shortage",
    [
        (0.0, 18, 28),
        (1.5, 21, 25),
        (4.0, 26, 20),
        (5.0, 28, 18),
    ],
)
def test_validated_counterfactual(
    context,
    capacity,
    allocated,
    shortage,
):

    result = simulate_capacity_change(
        context,
        "J003",
        capacity,
    )

    assert result["simulated_allocated_hours"] == allocated

    assert result["simulated_shortage_hours"] == shortage

    assert result["independent_validation"] == "VALID"

    assert result["independent_validation_checks"] == 9

    assert result["approval_granted"] is False

    assert result["revision_persisted"] is False

    assert result["authoritative_database_unchanged"]


def test_no_change_event_rejected(context):

    with pytest.raises(ReplanningError):

        simulate_capacity_change(
            context,
            "J003",
            6.0,
        )