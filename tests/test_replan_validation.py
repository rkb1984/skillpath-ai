"""Independent replan validation and adversarial tests."""

from dataclasses import FrozenInstanceError
from unittest.mock import patch

import pytest

from src.features.publication import canonical

from src.planning.work_evidence import reconcile_work

from src.planning.replanner import (
    ReplanDraft,
    build_replan,
)

from src.planning.replan_validation import (
    ReplanValidationError,
    validate_replan,
)

from test_replanner import (
    make_overlay,
    change_draft,
)

from test_work_evidence import (
    make_draft,
    make_completed,
    make_protected,
    AS_OF,
)


def scenario(
    *,
    draft=None,
    evidence=(),
    new_hours=2,
):

    if draft is None:
        draft = make_draft()

    overlay = make_overlay(
        draft,
        new_hours=new_hours,
    )

    work = reconcile_work(
        draft,
        evidence,
        as_of=AS_OF,
    )

    candidate = build_replan(
        draft,
        overlay,
        work,
    )

    return draft, overlay, work, candidate


def tamper(candidate, modify):

    data = candidate.as_dict()

    modify(data)

    return ReplanDraft(canonical(data))


def validate_tampered(
    modify,
    *,
    context=None,
):

    if context is None:
        context = scenario()

    draft, overlay, work, candidate = context

    changed = tamper(
        candidate,
        modify,
    )

    return validate_replan(
        draft,
        overlay,
        work,
        changed,
    )


def test_valid_replan():

    report = validate_replan(
        *scenario()
    ).as_dict()

    assert report["validation_status"] == "VALID"
    assert report["check_count"] == 9
    assert report["full_feasibility"] == "UNKNOWN"


def test_valid_capacity_shortage():

    report = validate_replan(
        *scenario(new_hours=0)
    ).as_dict()

    assert report["validation_status"] == "VALID"
    assert report["full_feasibility"] == "INFEASIBLE"
    assert report["unallocated_minutes"] == 120


def test_valid_completed_work():

    draft = make_draft()

    context = scenario(
        draft=draft,
        evidence=[make_completed(draft)],
    )

    assert validate_replan(
        *context
    ).as_dict()["validation_status"] == "VALID"


def test_valid_protected_work():

    draft = make_draft()

    context = scenario(
        draft=draft,
        evidence=[make_protected(draft)],
    )

    assert validate_replan(
        *context
    ).as_dict()["validation_status"] == "VALID"


def test_valid_protected_overload():

    draft = make_draft()

    context = scenario(
        draft=draft,
        evidence=[make_protected(draft)],
        new_hours=1,
    )

    report = validate_replan(
        *context
    ).as_dict()

    assert report["validation_status"] == "VALID"
    assert report["full_feasibility"] == "INFEASIBLE"
    assert report["protected_overload_minutes"] == 60


def test_valid_protected_prerequisite_conflict():

    draft = make_draft()

    context = scenario(
        draft=draft,
        evidence=[
            make_protected(
                draft,
                module_id="M002",
            )
        ],
    )

    assert validate_replan(
        *context
    ).as_dict()["full_feasibility"] == "INFEASIBLE"


def test_validator_does_not_call_replanner():

    context = scenario()

    with patch(
        "src.planning.replanner.build_replan",
        side_effect=AssertionError(
            "Allocation algorithm must not run"
        ),
    ):

        report = validate_replan(*context)

    assert report.as_dict()[
        "allocation_algorithm_reexecuted"
    ] is False


def test_deterministic_validation():

    context = scenario()

    first = validate_replan(*context)
    second = validate_replan(*context)

    assert first.content == second.content
    assert first.fingerprint == second.fingerprint


def test_validation_report_immutable():

    report = validate_replan(*scenario())

    with pytest.raises(FrozenInstanceError):

        report.content = b"changed"


@pytest.mark.parametrize(
    "key,value",
    [
        ("journey_id", "J999"),
        ("employee_id", "EMP999"),
        ("baseline_schedule_sha256", "a" * 64),
        ("capacity_overlay_sha256", "b" * 64),
        ("work_reconciliation_sha256", "c" * 64),
        ("decision_cutoff", "2026-12-08T09:00:00+05:30"),
        ("as_of", "2026-12-12T10:00:00+05:30"),
        ("window_start", "2026-12-14"),
        ("deadline_exclusive", "2027-02-01"),
        ("selection_mode", "LIVE"),
        ("status", "BLOCKED"),
    ],
)
def test_identity_tampering(key, value):

    with pytest.raises(
        ReplanValidationError,
        match="Identity or lineage",
    ):

        validate_tampered(
            lambda d: d.update({key: value})
        )


@pytest.mark.parametrize(
    "key,value",
    [
        ("required_minutes", 999),
        ("completed_minutes", 240),
        ("protected_minutes", 120),
        ("outstanding_minutes", 0),
        ("flexible_required_minutes", 0),
        ("flexible_allocated_minutes", 0),
        ("allocated_minutes", 0),
        ("unallocated_minutes", 120),
        ("revised_capacity_minutes", 999),
        ("eligible_capacity_minutes", 999),
        ("excluded_capacity_minutes", 0),
        ("protected_overload_minutes", 60),
        ("unknown_assessment_effort_count", 0),
        ("full_feasibility", "FEASIBLE"),
        ("learning_allocation_status", "SHORTAGE"),
        ("calendar_complete", False),
    ],
)
def test_summary_tampering(key, value):

    with pytest.raises(
        ReplanValidationError,
        match="summary mismatch",
    ):

        validate_tampered(
            lambda d: d.update({key: value})
        )


@pytest.mark.parametrize(
    "key,value",
    [
        ("capacity_reserved", True),
        ("conditional_only", False),
        ("eligible_for_execution", True),
        ("assessment_pass_inferred", True),
        ("approval_status", "APPROVED"),
    ],
)
def test_governance_bypass(key, value):

    with pytest.raises(
        ReplanValidationError,
        match="Unauthorized governance",
    ):

        validate_tampered(
            lambda d: d.update({key: value})
        )


@pytest.mark.parametrize(
    "minutes",
    [0, -1, 1.5, True],
)
def test_invalid_allocation_quantity(minutes):

    def modify(data):

        data["allocations"][0]["minutes"] = minutes

    with pytest.raises(ReplanValidationError):

        validate_tampered(modify)


def test_weekly_capacity_violation():

    def modify(data):

        data["allocations"][0]["minutes"] += 1

    with pytest.raises(
        ReplanValidationError,
        match="capacity exceeded",
    ):

        validate_tampered(modify)


def test_elapsed_allocation_rejected():

    def modify(data):

        data["allocations"][0][
            "week_start"
        ] = "2026-12-07"

    with pytest.raises(
        ReplanValidationError,
        match="elapsed or current week",
    ):

        validate_tampered(modify)


def test_unknown_module_rejected():

    def modify(data):

        data["allocations"][0][
            "module_id"
        ] = "M999"

    with pytest.raises(
        ReplanValidationError,
        match="unknown module",
    ):

        validate_tampered(modify)


def test_unknown_week_rejected():

    def modify(data):

        data["allocations"][0][
            "week_start"
        ] = "2027-02-01"

    with pytest.raises(
        ReplanValidationError,
        match="unknown week",
    ):

        validate_tampered(modify)


def test_week_sequence_tampering():

    def modify(data):

        data["allocations"][0][
            "within_week_sequence"
        ] = 99

    with pytest.raises(
        ReplanValidationError,
        match="within-week sequence",
    ):

        validate_tampered(modify)


def test_week_capacity_summary_tampering():

    def modify(data):

        data["weeks"][0][
            "revised_capacity_minutes"
        ] = 999

    with pytest.raises(
        ReplanValidationError,
        match="Weekly capacity reconciliation",
    ):

        validate_tampered(modify)


def test_module_requirement_tampering():

    def modify(data):

        data["modules"][0][
            "required_minutes"
        ] = 999

    with pytest.raises(
        ReplanValidationError,
        match="Module requirement changed",
    ):

        validate_tampered(modify)


def test_module_completion_anchor_tampering():

    def modify(data):

        data["modules"][0][
            "completion_week"
        ] = "2026-12-07"

    with pytest.raises(
        ReplanValidationError,
        match="Module reconciliation",
    ):

        validate_tampered(modify)


def test_prerequisite_removal():

    def modify(data):

        data["modules"][1][
            "prerequisite_ids"
        ] = []

    with pytest.raises(
        ReplanValidationError,
        match="Module requirement changed",
    ):

        validate_tampered(modify)


def test_removed_module():

    def modify(data):

        data["modules"].pop()

    with pytest.raises(
        ReplanValidationError,
        match="Selected modules",
    ):

        validate_tampered(modify)


def test_duplicate_module():

    def modify(data):

        data["modules"].append(
            data["modules"][0].copy()
        )

    with pytest.raises(
        ReplanValidationError,
        match="Duplicate candidate module",
    ):

        validate_tampered(modify)


def test_duplicate_week():

    def modify(data):

        data["weeks"].append(
            data["weeks"][0].copy()
        )

    with pytest.raises(
        ReplanValidationError,
        match="Duplicate candidate week",
    ):

        validate_tampered(modify)


def test_duplicate_flexible_allocation():

    def modify(data):

        data["allocations"].append(
            data["allocations"][0].copy()
        )

    with pytest.raises(
        ReplanValidationError,
        match="Duplicate flexible allocation",
    ):

        validate_tampered(modify)


def test_completed_evidence_removed():

    draft = make_draft()

    context = scenario(
        draft=draft,
        evidence=[make_completed(draft)],
    )

    with pytest.raises(
        ReplanValidationError,
        match="Completed evidence changed",
    ):

        validate_tampered(
            lambda d: d.update(completed_work=[]),
            context=context,
        )


def test_protected_commitment_removed():

    draft = make_draft()

    context = scenario(
        draft=draft,
        evidence=[make_protected(draft)],
    )

    def modify(data):

        data["allocations"] = [
            row
            for row in data["allocations"]
            if row["allocation_kind"] != "PROTECTED"
        ]

    with pytest.raises(
        ReplanValidationError,
        match="Protected commitment missing",
    ):

        validate_tampered(
            modify,
            context=context,
        )


def test_protected_commitment_moved():

    draft = make_draft()

    context = scenario(
        draft=draft,
        evidence=[make_protected(draft)],
    )

    def modify(data):

        for row in data["allocations"]:

            if row["allocation_kind"] == "PROTECTED":

                row["week_start"] = "2026-12-21"

    with pytest.raises(
        ReplanValidationError,
        match="Protected commitment changed",
    ):

        validate_tampered(
            modify,
            context=context,
        )


def test_overload_exception_removed():

    draft = make_draft()

    context = scenario(
        draft=draft,
        evidence=[make_protected(draft)],
        new_hours=1,
    )

    with pytest.raises(
        ReplanValidationError,
        match="exception mismatch",
    ):

        validate_tampered(
            lambda d: d.update(exceptions=[]),
            context=context,
        )


def test_fake_exception_rejected():

    def modify(data):

        data["exceptions"].append({
            "code": "FAKE_EXCEPTION",
        })

    with pytest.raises(
        ReplanValidationError,
        match="exception mismatch",
    ):

        validate_tampered(modify)


def test_unknown_field_rejected():

    with pytest.raises(
        ReplanValidationError,
        match="Unexpected replan contract fields",
    ):

        validate_tampered(
            lambda d: d.update(
                actual_assessment_pass=True
            )
        )


def test_independent_assessment_tampering():

    with pytest.raises(
        ReplanValidationError,
        match="Independent assessment",
    ):

        validate_tampered(
            lambda d: d.update(
                independent_assessments=[
                    {"assessment": "invented"}
                ]
            )
        )


@pytest.mark.parametrize(
    "key,value",
    [
        ("rubric_sha256", "b" * 64),
        ("assessment_duration_hours", 0),
        ("scheduled_week", "2027-01-04"),
        ("eligible_for_execution", True),
        ("review_status", "PASSED"),
        ("earliest_learning_completion_week", "2026-12-07"),
        ("prerequisite_pass_evaluation_ids", ["invented"]),
    ],
)
def test_module_evaluation_tampering(key, value):

    milestone = {
        "module_id": "M001",

        "evaluation_id": "MODULE:M001",

        "assessment_duration_hours": None,

        "rubric_sha256": "a" * 64,

        "prerequisite_pass_evaluation_ids": [],

        "scheduled_week": None,

        "review_status": "NOT_STARTED",
    }

    draft = change_draft(
        make_draft(),
        lambda schedule: schedule.update(
            module_evaluation_milestones=[
                milestone
            ]
        ),
    )

    context = scenario(draft=draft)

    def modify(data):

        data[
            "module_evaluation_milestones"
        ][0][key] = value

    with pytest.raises(
        ReplanValidationError,
        match="Module evaluation contract changed",
    ):

        validate_tampered(
            modify,
            context=context,
        )


def test_missing_calendar_uncertainty():

    draft = change_draft(
        make_draft(),
        lambda schedule: schedule.update(
            calendar_complete=False
        ),
    )

    report = validate_replan(
        *scenario(
            draft=draft,
            new_hours=0,
        )
    ).as_dict()

    assert report["validation_status"] == "VALID"
    assert report["full_feasibility"] == "UNKNOWN"


def test_validation_does_not_modify_inputs():

    context = scenario()

    before = [
        artifact.content
        for artifact in context
    ]

    validate_replan(*context)

    assert before == [
        artifact.content
        for artifact in context
    ]


def test_boolean_cannot_replace_integer():

    def modify(data):

        data["weeks"][0][
            "eligible_capacity_minutes"
        ] = False

    with pytest.raises(
        ReplanValidationError,
        match="Weekly capacity reconciliation",
    ):

        validate_tampered(modify)
