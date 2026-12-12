"""Assessment and governed human review dashboard tests."""

import os

from copy import deepcopy
from pathlib import Path

import pytest

from dashboard.services.runtime_context import (
    load_runtime_context,
)

from dashboard.services.assessment_service import (
    AssessmentError,
    load_assessment_inventory,
    select_assessment_record,
    build_assessment_summary,
    build_portfolio_assessment_summary,
    build_module_evaluation_records,
    select_module_evaluation,
    build_prerequisite_gate_records,
    build_diagnostic_records,
    calculate_illustrative_score,
    validate_assessment_specification,
)

from dashboard.services.human_governance_service import (
    HumanGovernanceError,
    simulate_human_review,
    load_review_history,
)

from dashboard.services.replanning_service import (
    database_fingerprint,
)

from dashboard.components.assessment_charts import (
    build_prerequisite_gate_chart,
    build_review_transition_chart,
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
def inventory(context):

    return load_assessment_inventory(
        context
    )


@pytest.fixture(scope="module")
def rubric(inventory):

    record = select_assessment_record(
        inventory,
        "J001",
    )

    return select_module_evaluation(
        record,
        "M001",
    )["rubric"]


def test_revision_inventory(inventory):

    assert len(inventory) == 6

    for journey in ("J001", "J002", "J003"):

        revisions = [
            row for row in inventory
            if row["journey_id"] == journey
        ]

        assert len(revisions) == 2

        assert len({
            row["evaluation_sha256"]
            for row in revisions
        }) == 1


@pytest.mark.parametrize(
    "journey,modules,unknown,gated,edges",
    [
        ("J001", 5, 6, 2, 2),
        ("J002", 4, 5, 0, 0),
        ("J003", 10, 11, 8, 10),
    ],
)
def test_assessment_summary(
    inventory,
    journey,
    modules,
    unknown,
    gated,
    edges,
):

    record = select_assessment_record(
        inventory,
        journey,
    )

    summary = build_assessment_summary(
        record
    )

    assert summary["module_evaluations"] == modules

    assert summary["independent_assessments"] == 1

    assert summary["unknown_effort_count"] == unknown

    assert summary["prerequisite_gated_modules"] == gated

    assert summary["prerequisite_gate_count"] == edges

    assert summary["recorded_scores"] == 0

    assert summary["recorded_signoffs"] == 0

    assert summary["executable_assessments"] == 0


def test_portfolio_inventory(inventory):

    result = build_portfolio_assessment_summary(
        inventory
    )

    assert result["journey_count"] == 3

    assert result["module_evaluations"] == 19

    assert result["independent_assessments"] == 3

    assert result["total_assessment_activities"] == 22

    assert result["prerequisite_gated_modules"] == 10

    assert result["prerequisite_gate_count"] == 12

    assert result["unknown_effort_count"] == 22


def test_independent_diagnostic(inventory):

    record = select_assessment_record(
        inventory,
        "J003",
    )

    diagnostic = build_diagnostic_records(
        record
    )[0]

    assert diagnostic["skill_id"] == "SK008"

    assert diagnostic["current_proficiency"] is None

    assert diagnostic[
        "incidental_selected_module_ids"
    ] == ["M010"]

    assert diagnostic["review_status"] == "DESIGN_REQUIRED"

    assert diagnostic["eligible_for_execution"] is False


def test_j003_prerequisite_graph(inventory):

    record = select_assessment_record(
        inventory,
        "J003",
    )

    modules = build_module_evaluation_records(
        record
    )

    gates = build_prerequisite_gate_records(
        record
    )

    figure = build_prerequisite_gate_chart(
        modules,
        gates,
    )

    assert len(figure.data[0].x) == 10

    assert len(figure.layout.annotations) == 10

    assert len({
        row["dependent_module_id"]
        for row in gates
    }) == 8


def test_rubric_score(rubric):

    result = calculate_illustrative_score(
        rubric,
        {
            "Functional correctness": 36,
            "Application of concepts": 26,
            "Quality and validation": 15,
            "Documentation": 8,
        },
    )

    assert result["total_score"] == 85

    assert result["numerical_threshold_met"]

    assert result["assessment_pass_inferred"] is False

    assert result["result_persisted"] is False

    assert result["progression_authorized"] is False


def test_below_threshold_score(rubric):

    result = calculate_illustrative_score(
        rubric,
        {
            row["criterion"]: 0

            for row in rubric["criteria"]
        },
    )

    assert result["total_score"] == 0

    assert result["numerical_threshold_met"] is False


def test_perfect_score_does_not_authorize(rubric):

    result = calculate_illustrative_score(
        rubric,
        {
            row["criterion"]: row["maximum_score"]

            for row in rubric["criteria"]
        },
    )

    assert result["total_score"] == 100

    assert result["assessment_pass_inferred"] is False

    assert result["progression_authorized"] is False


def test_invalid_score_rejected(rubric):

    points = {
        row["criterion"]: row["maximum_score"]

        for row in rubric["criteria"]
    }

    first = rubric["criteria"][0]["criterion"]

    points[first] += 1

    with pytest.raises(AssessmentError):

        calculate_illustrative_score(
            rubric,
            points,
        )


def test_tampered_rubric_rejected(inventory):

    record = deepcopy(
        select_assessment_record(
            inventory,
            "J001",
        )
    )

    record["evaluation"][
        "module_evaluations"
    ][0]["rubric"]["pass_threshold"] = 70

    with pytest.raises(AssessmentError):

        validate_assessment_specification(
            record
        )


def test_invented_signoff_rejected(inventory):

    record = deepcopy(
        select_assessment_record(
            inventory,
            "J001",
        )
    )

    record["evaluation"][
        "module_evaluations"
    ][0]["signoff"] = {
        "status": "PASS",
    }

    with pytest.raises(AssessmentError):

        validate_assessment_specification(
            record
        )


@pytest.mark.parametrize(
    "journey,scenario,expected",
    [
        (
            "J001",
            "AUTHORIZED_APPROVAL",
            "APPROVED",
        ),
        (
            "J002",
            "AUTHORIZED_APPROVAL",
            "APPROVED",
        ),
        (
            "J001",
            "AUTHORIZED_REJECTION",
            "REJECTED",
        ),
        (
            "J003",
            "AUTHORIZED_REJECTION",
            "REJECTED",
        ),
        (
            "J003",
            "AUTHORIZED_APPROVAL",
            "DENIED",
        ),
        (
            "J001",
            "MISSING_ACKNOWLEDGEMENT",
            "DENIED",
        ),
        (
            "J001",
            "PLANNER_APPROVAL",
            "DENIED",
        ),
        (
            "J001",
            "SELF_REVIEW",
            "DENIED",
        ),
        (
            "J001",
            "CROSS_JOURNEY_SCOPE",
            "DENIED",
        ),
        (
            "J001",
            "DELEGATED_AGENT_REVIEW",
            "DENIED",
        ),
        (
            "J001",
            "CONTENT_FINGERPRINT_MISMATCH",
            "DENIED",
        ),
    ],
)
def test_human_review_scenarios(
    context,
    journey,
    scenario,
    expected,
):

    before = database_fingerprint(
        context
    )

    result = simulate_human_review(
        context,
        journey,
        scenario,
    )

    assert result["outcome"] == expected

    assert result["passed"]

    assert result["sandbox_removed"]

    assert result[
        "immutable_revision_content_preserved"
    ]

    assert result[
        "authoritative_review_persisted"
    ] is False

    assert result[
        "learning_execution_authorized"
    ] is False

    assert result[
        "assessment_execution_authorized"
    ] is False

    assert database_fingerprint(
        context
    ) == before

    if expected == "DENIED":

        assert result[
            "denied_attempt_unchanged"
        ]

        assert result["review_receipt"] is None

        assert result["pending_currency"] == result[
            "final_currency"
        ]

    else:

        assert result["replay_unchanged"]

        assert result["review_receipt"] == result[
            "replay_receipt"
        ]


def test_approval_supersession(context):

    result = simulate_human_review(
        context,
        "J001",
        "AUTHORIZED_APPROVAL",
    )

    assert result["final_currency"][
        "classification"
    ] == "APPROVED_EVENT_ALIGNED"

    assert result["final_currency"][
        "effective_approved_revision"
    ]["version"] == 2

    transitions = {
        (
            row["from_status"],
            row["to_status"],
        )

        for row in result["new_review_history"]
    }

    assert transitions == {
        ("DRAFT", "PENDING_REVIEW"),
        ("APPROVED", "SUPERSEDED"),
        ("PENDING_REVIEW", "APPROVED"),
    }

    assert result["final_counts"][
        "review_history"
    ] == 15

    assert result["final_counts"][
        "requests"
    ] == 12

    chart = build_review_transition_chart(
        result
    )

    assert len(chart.data) == 2


def test_rejection_preserves_prior_approval(context):

    result = simulate_human_review(
        context,
        "J001",
        "AUTHORIZED_REJECTION",
    )

    assert result["outcome"] == "REJECTED"

    assert result["final_currency"][
        "effective_approved_revision"
    ]["version"] == 1

    assert result["final_currency"][
        "classification"
    ] == "APPROVED_EVENT_OUTDATED"


def test_authoritative_review_history(context):

    history = load_review_history(
        context
    )

    assert len(history) == 12

    assert all(
        row["to_status"] != "SUPERSEDED"

        for row in history
    )

    for journey in ("J001", "J002", "J003"):

        assert len(
            load_review_history(
                context,
                journey,
            )
        ) == 4


def test_invalid_review_scenario(context):

    with pytest.raises(HumanGovernanceError):

        simulate_human_review(
            context,
            "J001",
            "UNSUPPORTED_SCENARIO",
        )

def test_assessment_governance_page_routing(context):

    import json

    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    from dashboard.views.assessment_governance import (
        TAB_NAMES,
    )

    # Resolve the repository root from the test file.
    project_root = Path(__file__).resolve().parents[2]

    app_path = (
        project_root
        / "dashboard"
        / "app.py"
    )

    assert app_path.is_file(), (
        f"Application entrypoint not found: {app_path}"
    )

    before = database_fingerprint(context)

    app = AppTest.from_file(
        str(app_path),
        default_timeout=180,
    ).run()

    assert not app.exception, [
        row.message
        for row in app.exception
    ]

    app.session_state["active_context"] = context

    app.session_state["active_report"] = json.loads(
        context.report_path.read_text(
            encoding="utf-8"
        )
    )

    navigation = next(
        radio
        for radio in app.radio
        if radio.label == "Navigation"
    )

    assert "Assessment & Governance" in navigation.options

    navigation.set_value(
        "Assessment & Governance"
    ).run()

    assert not app.exception, [
        row.message
        for row in app.exception
    ]

    assert not app.error, [
        row.value
        for row in app.error
    ]

    actual_tabs = [
        tab.label
        for tab in app.tabs
    ]

    assert actual_tabs == TAB_NAMES, (
        f"Expected tabs: {TAB_NAMES}; "
        f"Actual tabs: {actual_tabs}"
    )

    assert len(actual_tabs) == 8

    assert database_fingerprint(context) == before