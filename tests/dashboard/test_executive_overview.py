"""Regression tests for the integrated executive read model."""

import json
import os

from copy import deepcopy
from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest

from dashboard.services.runtime_context import (
    load_runtime_context,
)

from dashboard.services.replanning_service import (
    database_fingerprint,
)

from dashboard.services.executive_overview_service import (
    ExecutiveOverviewError,
    load_executive_overview,
    reconcile_executive_model,
    build_management_exceptions,
    verify_canonical_fingerprints,
)

from dashboard.components import executive_charts as charts

from dashboard.components.common_ui import (
    format_hours,
    format_percentage,
    format_count,
    format_boolean,
)

from dashboard.views.executive_overview import TAB_NAMES


PROJECT_ROOT = Path(__file__).resolve().parents[2]

APP_PATH = PROJECT_ROOT / "dashboard" / "app.py"


EXPECTED_CRITICAL_ALERT = (
    "J003: 25.0 hours of required learning remain unallocated. "
    "Review learning capacity, workload and target deadline."
)


@pytest.fixture(scope="module")
def context():

    run_directory = os.environ.get("DEMO_RUN")

    assert run_directory, "DEMO_RUN must be configured."

    return load_runtime_context(
        Path(run_directory)
    )


@pytest.fixture(scope="module")
def model(context):

    before = database_fingerprint(context)

    result = load_executive_overview(context)

    assert database_fingerprint(context) == before

    return result


@pytest.fixture
def executive_app(context):

    app = AppTest.from_file(
        str(APP_PATH),
        default_timeout=180,
    ).run()

    assert not app.exception

    app.session_state["active_context"] = context

    app.session_state["active_report"] = json.loads(
        context.report_path.read_text(
            encoding="utf-8"
        )
    )

    app.run()

    assert_valid_executive_app(app)

    return app


def assert_valid_executive_app(app):

    assert not app.exception, [
        row.message
        for row in app.exception
    ]

    assert [
        row.value
        for row in app.error
    ] == [EXPECTED_CRITICAL_ALERT]


def find_tables(app, required_columns):

    return [
        element.value
        for element in app.dataframe
        if required_columns.issubset(
            element.value.columns
        )
    ]

def test_executive_scorecard(model):

    score = model["scorecard"]

    expected = {
        "total_journeys": 4,
        "actionable_journeys": 3,
        "blocked_journeys": 1,
        "actionable_ratio": 0.75,
        "required_learning_hours": 90,
        "baseline_allocated_hours": 80,
        "revised_allocated_hours": 65,
        "revised_shortage_hours": 25,
        "revised_allocation_ratio": 65 / 90,
        "capacity_loss_hours": 33,
        "shortage_increase_hours": 15,
        "weighted_evidence_coverage": 39 / 44,
        "unknown_assessment_effort": 22,
        "governance_intervention_journeys": 3,
        "journeys_requiring_attention": 4,
        "event_aligned_approvals": 0,
        "management_exception_count": 7,
        "critical_exception_count": 1,
    }

    assert set(score) == set(expected)

    for key, value in expected.items():

        assert score[key] == pytest.approx(value)


def test_quality_record_conservation(model):

    health = model["data_health"]

    assert health["structured_datasets"] == 15

    assert health["input_records"] == 241
    assert health["accepted_records"] == 235
    assert health["quarantined_records"] == 4
    assert health["deferred_records"] == 2

    assert health["input_records"] == (
        health["accepted_records"]
        + health["quarantined_records"]
        + health["deferred_records"]
    )

    assert health["pending_review_records"] == 5
    assert health["pending_feature_requests"] == 2

    assert health["acceptance_ratio"] == pytest.approx(
        235 / 241
    )


def test_feature_inventory_integrity(model):

    health = model["data_health"]

    assert health["feature_family_count"] == 12
    assert health["feature_record_count"] == 202
    assert health["registered_field_count"] == 151

    assert health["recorded_feature_audit_status"] == "PASS"

    assert health["recorded_audit_protected_files"] == 34

    assert health["fresh_canonical_files_verified"] == 14

    assert sum(
        health["feature_family_counts"].values()
    ) == 202


def test_competency_portfolio(model):

    competency = model["competency"]

    assert competency["required_skills"] == 18
    assert competency["observed_skills"] == 15
    assert competency["unknown_skills"] == 3
    assert competency["development_gap_count"] == 11
    assert competency["strength_count"] == 4

    assert competency["observed_weight"] == 39
    assert competency["total_weight"] == 44

    assert competency["weighted_coverage"] == pytest.approx(
        39 / 44
    )

    assert competency["attainment_lower"] == pytest.approx(
        21.916666666666668 / 44
    )

    assert competency["attainment_upper"] == pytest.approx(
        26.916666666666668 / 44
    )

    assert competency["complete_evidence_journeys"] == 0

    assert all(
        row["complete_evidence_attainment"] is None
        for row in competency["journeys"]
    )


@pytest.mark.parametrize(
    "journey_id, required, allocated, shortage, capacity",
    [
        ("J001", 24, 24, 0, 96),
        ("J002", 20, 20, 0, 72),
        ("J003", 46, 36, 10, 36),
    ],
)
def test_baseline_journey_quantities(
    model,
    journey_id,
    required,
    allocated,
    shortage,
    capacity,
):

    row = next(
        row for row in model["baseline"]["journeys"]
        if row["journey_id"] == journey_id
    )

    assert row["required_hours"] == required
    assert row["allocated_hours"] == allocated
    assert row["unallocated_hours"] == shortage
    assert row["capacity_hours"] == capacity

    assert required == allocated + shortage


def test_operational_portfolio(model):

    operations = model["operational"]

    assert operations["journey_count"] == 3
    assert operations["unique_event_count"] == 3

    assert operations["required_hours"] == 90
    assert operations["original_capacity_hours"] == 204
    assert operations["revised_capacity_hours"] == 171

    assert operations["capacity_delta_hours"] == -33

    assert operations["eligible_capacity_hours"] == 145
    assert operations["excluded_capacity_hours"] == 26

    assert operations["before_allocated_hours"] == 80
    assert operations["after_allocated_hours"] == 65

    assert operations["before_unallocated_hours"] == 10
    assert operations["after_unallocated_hours"] == 25

    assert operations["completed_hours"] == 0

    assert operations["infeasible_journeys"] == 1
    assert operations["unknown_feasibility_journeys"] == 2


def test_assessment_portfolio(model):

    assessment = model["assessment"]

    assert assessment["module_evaluations"] == 19
    assert assessment["independent_assessments"] == 3
    assert assessment["total_assessment_activities"] == 22

    assert assessment["unknown_effort_count"] == 22

    assert assessment["prerequisite_gated_modules"] == 10
    assert assessment["prerequisite_gate_count"] == 12

    assert assessment["reviewers_assigned"] == 0
    assert assessment["recorded_scores"] == 0
    assert assessment["recorded_signoffs"] == 0
    assert assessment["executable_assessments"] == 0


def test_authoritative_governance(model):

    governance = model["governance"]

    assert governance["latest_draft_revisions"] == 3
    assert governance["effective_approved_revisions"] == 2

    assert governance["outdated_approvals"] == 2
    assert governance["event_aligned_approvals"] == 0

    assert governance["journeys_without_approval"] == 1

    assert governance["management_intervention_journeys"] == 3

    assert governance["learning_execution_authorized"] == 0
    assert governance["assessment_execution_authorized"] == 0

    assert governance["authoritative_review_history_count"] == 12


def test_recorded_system_reliability(model):

    system = model["system_health"]

    monitoring = system["recorded_monitoring"]

    assert system["pipeline_status"] == "SUCCESS"

    assert system["pipeline_stages"] == 13
    assert system["successful_stages"] == 13

    assert monitoring["total_deliveries"] == 6
    assert monitoring["successful_receipts"] == 6
    assert monitoring["unique_confirmed_events"] == 3
    assert monitoring["repeated_receipts"] == 3

    assert monitoring["automatic_approvals"] == 0

    assert system["event_success_ratio"] == 1

    assert system["measurement_scope"] == (
        "RECORDED_PIPELINE_EXECUTION"
    )


def test_executive_reconciliation_certificate(model):

    result = model["reconciliation"]

    assert result["status"] == "PASS"
    assert result["check_count"] == 51

    assert len(result["checks"]) == 51

    assert len({
        row["control"]
        for row in result["checks"]
    }) == 51

    assert all(
        row["status"] == "PASS"
        for row in result["checks"]
    )


def test_management_exception_register(model):

    exceptions = build_management_exceptions(model)

    assert exceptions == model["exceptions"]

    assert len(exceptions) == 7

    assert exceptions[0]["severity"] == "CRITICAL"
    assert exceptions[0]["journey_id"] == "J003"

    assert exceptions[0]["exception_code"] == (
        "INFEASIBLE_LEARNING_PLAN"
    )

    assert sum(
        row["severity"] == "HIGH"
        for row in exceptions
    ) == 5

    assert sum(
        row["severity"] == "MEDIUM"
        for row in exceptions
    ) == 1

    assert all(
        row["feature_release_id"]
        == model["lineage"]["feature_release_id"]
        for row in exceptions
    )


def test_decision_traceability(model, context):

    lineage = model["lineage"]

    assert lineage["revision_count"] == 6

    assert lineage["feature_release_id"] == (
        context.feature_release_id
    )

    assert lineage["decision_cutoff"] == (
        context.decision_cutoff
    )

    assert lineage["source_commit"] == (
        context.source_commit
    )

    assert len({
        row["revision_id"]
        for row in lineage["revisions"]
    }) == 6


def test_executive_model_serialization(model):

    serialized = json.dumps(
        model,
        allow_nan=False,
    )

    restored = json.loads(serialized)

    assert restored == model


def test_read_only_execution_contract(model, context):

    integrity = model["integrity"]

    assert integrity["authoritative_database_unchanged"]

    assert not integrity["recommendations_reexecuted"]
    assert not integrity["schedules_reexecuted"]
    assert not integrity["review_decisions_executed"]

    assert integrity["database_sha256"] == (
        database_fingerprint(context)
    )

@pytest.mark.parametrize(
    "section, field, value, expected_control",
    [
        (
            "operational",
            "required_hours",
            91,
            "required_workload_parity",
        ),
        (
            "operational",
            "after_allocated_hours",
            66,
            "revised_workload_conservation",
        ),
        (
            "operational",
            "eligible_capacity_hours",
            146,
            "eligible_capacity_conservation",
        ),
        (
            "assessment",
            "module_evaluations",
            38,
            "learning_module_evaluation_parity",
        ),
        (
            "assessment",
            "independent_assessments",
            4,
            "diagnostic_requirement_parity",
        ),
    ],
)
def test_reject_inconsistent_executive_quantities(
    model,
    section,
    field,
    value,
    expected_control,
):

    altered = deepcopy(model)

    altered[section][field] = value

    with pytest.raises(
        ExecutiveOverviewError,
        match=expected_control,
    ):

        reconcile_executive_model(altered)


def test_reject_monitoring_shortage_mismatch(model):

    altered = deepcopy(model)

    altered["system_health"][
        "recorded_monitoring"
    ]["unallocated_learning_hours"] = 24

    with pytest.raises(
        ExecutiveOverviewError,
        match="monitoring_shortage_parity",
    ):

        reconcile_executive_model(altered)


def test_reject_missing_governance_journey(model):

    altered = deepcopy(model)

    altered["governance"]["journeys"].pop()

    with pytest.raises(
        ExecutiveOverviewError,
        match="governance_population",
    ):

        reconcile_executive_model(altered)


def test_reject_duplicate_operational_journey(model):

    altered = deepcopy(model)

    altered["operational"]["journeys"].append(
        deepcopy(
            altered["operational"]["journeys"][0]
        )
    )

    with pytest.raises(
        ExecutiveOverviewError,
        match="Duplicate reporting identity",
    ):

        reconcile_executive_model(altered)


def test_reject_cross_employee_identity(model):

    altered = deepcopy(model)

    altered["governance"]["journeys"][0][
        "employee_id"
    ] = "INCORRECT_EMPLOYEE"

    with pytest.raises(
        ExecutiveOverviewError,
        match="employee_identity",
    ):

        reconcile_executive_model(altered)


def test_reject_incorrect_canonical_fingerprint(context):

    from dashboard.services.feature_store_service import (
        load_manifest,
    )

    manifest = deepcopy(
        load_manifest(context)
    )

    filename = next(
        iter(manifest["files"])
    )

    manifest["files"][filename] = "0" * 64

    with pytest.raises(
        ExecutiveOverviewError,
        match="Canonical artifact fingerprint mismatch",
    ):

        verify_canonical_fingerprints(
            context,
            manifest,
        )


@pytest.mark.parametrize(
    "builder, section",
    [
        (
            charts.build_journey_readiness_chart,
            "readiness",
        ),
        (
            charts.build_competency_interval_chart,
            "competency",
        ),
        (
            charts.build_skill_readiness_chart,
            "competency",
        ),
        (
            charts.build_portfolio_workload_chart,
            "operational",
        ),
        (
            charts.build_portfolio_capacity_waterfall,
            "operational",
        ),
        (
            charts.build_journey_shortage_chart,
            "operational",
        ),
        (
            charts.build_governance_exposure_chart,
            "governance",
        ),
        (
            charts.build_assessment_readiness_chart,
            "assessment",
        ),
        (
            charts.build_quality_reconciliation_chart,
            "data_health",
        ),
        (
            charts.build_feature_inventory_chart,
            "data_health",
        ),
        (
            charts.build_pipeline_duration_chart,
            "system_health",
        ),
    ],
)
def test_executive_chart_serialization(
    model,
    builder,
    section,
):

    figure = builder(
        model[section]
    )

    assert len(figure.data) > 0

    payload = json.loads(
        figure.to_json()
    )

    assert payload["data"]
    assert payload["layout"]


def test_workload_chart_quantities(model):

    figure = charts.build_portfolio_workload_chart(
        model["operational"]
    )

    traces = {
        trace.name: list(trace.y)
        for trace in figure.data
    }

    assert traces["Completed"] == [0, 0]
    assert traces["Allocated"] == [80, 65]
    assert traces["Unallocated"] == [10, 25]

    assert sum(
        values[0]
        for values in traces.values()
    ) == 90

    assert sum(
        values[1]
        for values in traces.values()
    ) == 90


def test_capacity_waterfall_quantities(model):

    figure = charts.build_portfolio_capacity_waterfall(
        model["operational"]
    )

    trace = figure.data[0]

    assert list(trace.y) == [
        204,
        -33,
        0,
        -26,
        0,
    ]

    assert list(trace.measure) == [
        "absolute",
        "relative",
        "total",
        "relative",
        "total",
    ]


def test_competency_chart_bounds(model):

    figure = charts.build_competency_interval_chart(
        model["competency"]
    )

    journey_rows = model["competency"]["journeys"]

    assert len(figure.data) == len(journey_rows) + 1

    for trace, row in zip(
        figure.data[:-1],
        journey_rows,
        strict=True,
    ):

        assert list(trace.x) == pytest.approx([
            row["attainment_lower"] * 100,
            row["attainment_upper"] * 100,
        ])


@pytest.mark.parametrize(
    "formatter, value, expected",
    [
        (format_hours, None, "Unknown"),
        (format_hours, 0, "0.0 h"),
        (format_percentage, None, "Unknown"),
        (format_percentage, 0, "0.0%"),
        (format_count, None, "Unknown"),
        (format_count, 0, "0"),
        (format_boolean, None, "Unknown"),
        (format_boolean, False, "No"),
        (format_boolean, True, "Yes"),
    ],
)
def test_unknown_value_formatting(
    formatter,
    value,
    expected,
):

    assert formatter(value) == expected


def test_no_context_landing_page():

    app = AppTest.from_file(
        str(APP_PATH),
        default_timeout=180,
    ).run()

    assert not app.exception
    assert not app.error

    assert len(app.tabs) == 0

    assert any(
        row.value == "SkillPath AI"
        for row in app.title
    )


def test_executive_tab_inventory(executive_app):

    assert [
        row.label
        for row in executive_app.tabs
    ] == TAB_NAMES

    assert len(executive_app.tabs) == 7


def test_expected_critical_business_alert(executive_app):

    assert_valid_executive_app(executive_app)


def test_executive_displayed_metrics(executive_app):

    expected = {
        "Actionable Journeys": "3 / 4",
        "Revised Allocation Rate": "72.2%",
        "Revised Learning Shortage": "25.0 h",
        "Governance Intervention Journeys": "3",
        "Required Learning": "90.0 h",
        "Weighted Evidence Coverage": "88.6%",
        "Unknown Assessment Effort": "22",
        "Event-aligned Approvals": "0",
        "Critical Exceptions": "1",
        "High Exceptions": "5",
        "Medium Exceptions": "1",
        "Eligible Revised Capacity": "145.0 h",
        "Baseline Allocation": "80.0 h",
        "Revised Allocation": "65.0 h",
        "Outdated Approvals": "2",
        "Journeys Without Approval": "1",
        "Module Evaluations": "19",
        "Independent Diagnostics": "3",
        "Recorded Human Sign-offs": "0",
        "Data Acceptance Rate": "97.51%",
        "Published Feature Records": "202",
        "Successful Pipeline Stages": "13 / 13",
        "Recorded Event Success Rate": "100.0%",
        "Cross-service Reconciliation": "PASS",
        "Reconciliation Controls": "51",
        "Persisted Plan Revisions": "6",
    }

    for label, value in expected.items():

        actual = [
            row.value
            for row in executive_app.metric
            if row.label == label
        ]

        assert value in actual, (
            label,
            value,
            actual,
        )


def test_competency_filter_and_reset(executive_app):

    columns = {
        "journey_id",
        "skill_id",
        "current_proficiency",
        "target_proficiency",
    }

    widget = next(
        row
        for row in executive_app.selectbox
        if row.label == "Filter Competency Journey"
    )

    widget.set_value("J003").run()

    assert_valid_executive_app(executive_app)

    tables = find_tables(
        executive_app,
        columns,
    )

    assert len(tables) == 1

    frame = tables[0]

    assert len(frame) == 7

    assert set(
        frame["journey_id"]
    ) == {"J003"}

    widget = next(
        row
        for row in executive_app.selectbox
        if row.label == "Filter Competency Journey"
    )

    widget.set_value("All journeys").run()

    assert_valid_executive_app(executive_app)

    tables = find_tables(
        executive_app,
        columns,
    )

    assert len(tables) == 1

    assert len(tables[0]) == 18

    assert set(
        tables[0]["journey_id"]
    ) == {
        "J001",
        "J002",
        "J003",
    }


def test_exception_severity_filter(executive_app):

    widget = next(
        row
        for row in executive_app.multiselect
        if row.label == "Filter Exception Severity"
    )

    widget.set_value(
        ["CRITICAL"]
    ).run()

    assert_valid_executive_app(executive_app)

    tables = find_tables(
        executive_app,
        {
            "Severity",
            "Journey",
            "Exception",
            "Business impact",
        },
    )

    assert len(tables) == 2

    assert sorted(
        len(frame)
        for frame in tables
    ) == [1, 7]

    frame = next(
        frame
        for frame in tables
        if len(frame) == 1
    )

    assert frame.iloc[0]["Severity"] == "CRITICAL"
    assert frame.iloc[0]["Journey"] == "J003"

    assert frame.iloc[0]["Exception"] == (
        "INFEASIBLE_LEARNING_PLAN"
    )


def test_executive_ui_database_preservation(context):

    before = database_fingerprint(context)

    app = AppTest.from_file(
        str(APP_PATH),
        default_timeout=180,
    ).run()

    app.session_state["active_context"] = context

    app.session_state["active_report"] = json.loads(
        context.report_path.read_text(
            encoding="utf-8"
        )
    )

    app.run()

    assert_valid_executive_app(app)

    assert database_fingerprint(context) == before