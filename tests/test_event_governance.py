"""Operational projection and explicit review-governance tests."""

from dataclasses import FrozenInstanceError

import pytest

from src.features.publication import canonical

from src.planning.repository import RepositoryError

from src.planning.scheduler import schedule_batch

from src.planning.operational_projection import (
    project_revision,
)

from test_event_repository import (
    event_case,
    operational_inputs,
    consume,
    inventory,
)

from test_plan_repository import (
    repo,
    context,
    save,
    review,
)

from test_scheduler import calendar, item

from test_learning_recommender import example


def event_revision(event_case, *, new_hours=2):

    repository, _, draft, _, parent = event_case

    result = consume(
        repository,
        operational_inputs(
            draft,
            new_hours=new_hours,
        ),
        parent,
    )

    return repository, parent, result["revision_id"]


def test_baseline_projection(event_case):

    repository, _, draft, _, parent = event_case

    projection = project_revision(
        repository, parent
    ).as_dict()

    baseline = draft.as_dict()["schedule"]

    assert projection["schedule_source"] == (
        "BASELINE_SCHEDULE"
    )

    assert projection["allocations"] == (
        baseline["allocations"]
    )

    assert projection["event_ids"] == []

    assert projection["review_status"] == "APPROVED"


def test_operational_projection(event_case):

    repository, parent, revision = event_revision(
        event_case
    )

    projection = project_revision(
        repository, revision
    ).as_dict()

    persisted = repository.get(
        revision
    )["content"]["replanning"]

    assert projection["schedule_source"] == (
        "OPERATIONAL_REPLAN"
    )

    assert projection["allocations"] == (
        persisted["replan"]["allocations"]
    )

    assert projection["weeks"] == (
        persisted["replan"]["weeks"]
    )

    assert projection["event_ids"] == [
        "EVT-TEST-001"
    ]

    assert projection["parent_id"] == parent


def test_projection_uses_operational_capacity(event_case):

    repository, _, revision = event_revision(
        event_case
    )

    projection = project_revision(
        repository, revision
    ).as_dict()

    # Four weeks of six hours, less four hours
    # removed by the synthetic event.

    assert projection["capacity_minutes"] == 1200

    # Exclude the already-started first week.

    assert projection["eligible_capacity_minutes"] == 840


def test_projection_preserves_timeline(event_case):

    repository, _, revision = event_revision(
        event_case
    )

    projection = project_revision(
        repository, revision
    ).as_dict()

    bundle = repository.get(
        revision
    )["content"]["replanning"]

    assert projection["timeline_diff"] == (
        bundle["timeline_diff"]
    )

    assert projection["timeline_diff_sha256"] == (
        bundle["timeline_diff_sha256"]
    )


def test_projection_deterministic(event_case):

    repository, _, revision = event_revision(
        event_case
    )

    first = project_revision(
        repository, revision
    )

    second = project_revision(
        repository, revision
    )

    assert first.content == second.content

    assert first.fingerprint == second.fingerprint


def test_projection_immutable(event_case):

    repository, _, revision = event_revision(
        event_case
    )

    projection = project_revision(
        repository, revision
    )

    with pytest.raises(FrozenInstanceError):

        projection.content = b"changed"


def test_projection_does_not_authorize_execution(event_case):

    repository, _, revision = event_revision(
        event_case
    )

    review(repository, revision, "SUBMIT")

    review(repository, revision, "APPROVE")

    projection = project_revision(
        repository, revision
    ).as_dict()

    assert projection["review_status"] == "APPROVED"

    assert projection["conditional_only"] is True

    assert projection["capacity_reserved"] is False

    assert projection[
        "assessment_execution_authorized"
    ] is False

    assert projection["assessment_pass_inferred"] is False


def test_review_does_not_mutate_candidate(event_case):

    repository, _, revision = event_revision(
        event_case
    )

    before = repository.get(revision)

    review(repository, revision, "SUBMIT")

    review(repository, revision, "APPROVE")

    after = repository.get(revision)

    assert before["content"] == after["content"]

    assert before["content_sha256"] == (
        after["content_sha256"]
    )

    assert after["status"] == "APPROVED"

    assert after["content"]["replanning"]["replan"][
        "approval_status"
    ] == "NOT_PERSISTED"


def test_projection_tracks_review_state(event_case):

    repository, _, revision = event_revision(
        event_case
    )

    draft = project_revision(
        repository, revision
    ).as_dict()

    review(repository, revision, "SUBMIT")

    pending = project_revision(
        repository, revision
    ).as_dict()

    review(repository, revision, "APPROVE")

    approved = project_revision(
        repository, revision
    ).as_dict()

    assert draft["review_status"] == "DRAFT"

    assert pending["review_status"] == "PENDING_REVIEW"

    assert approved["review_status"] == "APPROVED"

    assert (
        draft["schedule_sha256"]
        == pending["schedule_sha256"]
        == approved["schedule_sha256"]
    )


def test_old_approval_survives_pending_review(event_case):

    repository, parent, revision = event_revision(
        event_case
    )

    review(repository, revision, "SUBMIT")

    assert project_revision(
        repository, parent
    ).as_dict()["review_status"] == "APPROVED"


def test_unknown_acknowledgement_required(event_case):

    repository, parent, revision = event_revision(
        event_case
    )

    review(repository, revision, "SUBMIT")

    before = inventory(repository)

    with pytest.raises(
        RepositoryError,
        match="acknowledgement",
    ):

        review(
            repository,
            revision,
            "APPROVE",
            acknowledge_unknown=False,
        )

    assert inventory(repository) == before

    assert repository.get(parent)["status"] == "APPROVED"

    assert repository.get(revision)["status"] == (
        "PENDING_REVIEW"
    )


def test_replacement_approval_is_explicit(event_case):

    repository, parent, revision = event_revision(
        event_case
    )

    review(repository, revision, "SUBMIT")

    review(
        repository,
        revision,
        "APPROVE",
        acknowledge_unknown=True,
    )

    assert repository.get(parent)["status"] == (
        "SUPERSEDED"
    )

    assert repository.get(revision)["status"] == "APPROVED"

    approval = repository.get(revision)["history"][-1]

    supersession = repository.get(parent)["history"][-1]

    assert approval["request_id"] == (
        supersession["request_id"]
    )


def test_rejected_replan_remains_readable(event_case):

    repository, parent, revision = event_revision(
        event_case
    )

    review(repository, revision, "SUBMIT")

    review(repository, revision, "REJECT")

    projection = project_revision(
        repository, revision
    ).as_dict()

    assert projection["review_status"] == "REJECTED"

    assert projection["schedule_source"] == (
        "OPERATIONAL_REPLAN"
    )

    assert projection["event_ids"] == [
        "EVT-TEST-001"
    ]

    assert repository.get(parent)["status"] == "APPROVED"


@pytest.fixture
def unresolved_case(repo, context):

    items = [
        item(
            calendar(
                example(context),
                (6, 6, 6, 6),
                end="2027-01-04",
            )
        )
    ]

    draft = schedule_batch(items)[0]

    initial = save(repo, items)

    parent = next(
        iter(initial.values())
    )["revision_id"]

    return repo, draft, parent


def test_unresolved_draft_requires_resolution(unresolved_case):

    repository, draft, parent = unresolved_case

    artifacts = operational_inputs(draft)

    before = inventory(repository)

    with pytest.raises(
        RepositoryError,
        match="Resolve latest draft",
    ):

        consume(
            repository, artifacts, parent
        )

    assert inventory(repository) == before


def test_explicit_draft_resolution(unresolved_case):

    repository, draft, parent = unresolved_case

    original = repository.get(parent)["content"]

    review(repository, parent, "SUBMIT")

    review(repository, parent, "REJECT")

    result = consume(
        repository,
        operational_inputs(draft),
        parent,
    )

    previous = repository.get(parent)

    assert previous["status"] == "REJECTED"

    assert previous["content"] == original

    assert [
        row["to_status"]
        for row in previous["history"]
    ] == [
        "DRAFT",
        "PENDING_REVIEW",
        "REJECTED",
    ]

    assert result["parent_id"] == parent

    assert result["version"] == 2

    assert result["status"] == "DRAFT"


def test_creator_cannot_reject_own_draft(unresolved_case):

    repository, _, parent = unresolved_case

    review(repository, parent, "SUBMIT")

    before = inventory(repository)

    with pytest.raises(
        RepositoryError,
        match="Creator cannot review",
    ):

        review(
            repository,
            parent,
            "REJECT",
            actor="planner",
        )

    assert inventory(repository) == before


def test_planner_cannot_reject_draft(unresolved_case):

    repository, _, parent = unresolved_case

    review(repository, parent, "SUBMIT")

    before = inventory(repository)

    with pytest.raises(RepositoryError):

        review(
            repository,
            parent,
            "REJECT",
            actor="another-planner",
            role="PLANNER",
        )

    assert inventory(repository) == before


@pytest.fixture
def infeasible_event_case(repo, context):

    # Deliberately constrain the planning horizon.
    # Baseline: two weeks of six hours.
    # Event: second week reduced to zero.
    # After temporal filtering no future capacity remains.

    items = [
        item(
            calendar(
                example(context),
                (6, 6),
                end="2026-12-21",
            )
        )
    ]

    draft = schedule_batch(items)[0]

    initial = save(repo, items)

    parent = next(
        iter(initial.values())
    )["revision_id"]

    review(repo, parent, "SUBMIT")

    review(repo, parent, "REJECT")

    result = consume(
        repo,
        operational_inputs(
            draft,
            new_hours=0,
        ),
        parent,
    )

    assert result["full_feasibility"] == "INFEASIBLE"

    return repo, parent, result["revision_id"]


def test_infeasible_candidate_can_be_persisted(
    infeasible_event_case,
):

    repository, _, revision = infeasible_event_case

    projection = project_revision(
        repository, revision
    ).as_dict()

    assert projection["review_status"] == "DRAFT"

    assert projection["full_feasibility"] == "INFEASIBLE"

    assert projection["allocated_minutes"] == 0

    assert projection["unallocated_minutes"] > 0


@pytest.mark.parametrize("acknowledgement", [False, True])
def test_infeasible_approval_prohibited(
    infeasible_event_case,
    acknowledgement,
):

    repository, parent, revision = infeasible_event_case

    review(repository, revision, "SUBMIT")

    before = inventory(repository)

    with pytest.raises(
        RepositoryError,
        match="Infeasible plan cannot be approved",
    ):

        review(
            repository,
            revision,
            "APPROVE",
            acknowledge_unknown=acknowledgement,
        )

    assert inventory(repository) == before

    assert repository.get(parent)["status"] == "REJECTED"

    assert repository.get(revision)["status"] == (
        "PENDING_REVIEW"
    )


def test_infeasible_candidate_can_be_rejected(
    infeasible_event_case,
):

    repository, _, revision = infeasible_event_case

    review(repository, revision, "SUBMIT")

    review(repository, revision, "REJECT")

    projection = project_revision(
        repository, revision
    ).as_dict()

    assert projection["review_status"] == "REJECTED"

    assert projection["full_feasibility"] == "INFEASIBLE"


def test_infeasible_replan_overrides_baseline_feasibility(
    repo, context,
):

    # Original plan has three weeks of six hours.
    # This provides sufficient learning capacity for the
    # existing synthetic recommendation fixture.
    #
    # Event removes the second week's capacity.
    # The first week is elapsed/current at evaluation.
    # Only six future hours remain.

    items = [
        item(
            calendar(
                example(context),
                (6, 6, 6),
                end="2026-12-28",
            )
        )
    ]

    draft = schedule_batch(items)[0]

    baseline = draft.as_dict()["schedule"]

    assert baseline["full_feasibility"] == "UNKNOWN"

    initial = save(repo, items)

    parent = next(
        iter(initial.values())
    )["revision_id"]

    review(repo, parent, "SUBMIT")

    review(repo, parent, "APPROVE")

    result = consume(
        repo,
        operational_inputs(
            draft,
            new_hours=0,
        ),
        parent,
    )

    revision = result["revision_id"]

    assert result["full_feasibility"] == "INFEASIBLE"

    review(repo, revision, "SUBMIT")

    before = inventory(repo)

    with pytest.raises(
        RepositoryError,
        match="Infeasible plan cannot be approved",
    ):

        review(
            repo,
            revision,
            "APPROVE",
            acknowledge_unknown=True,
        )

    assert inventory(repo) == before

    assert repo.get(parent)["status"] == "APPROVED"

    assert repo.get(revision)["status"] == "PENDING_REVIEW"
