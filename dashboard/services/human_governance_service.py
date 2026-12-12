"""Isolated simulation of the original human review workflow."""

import json

from dashboard.services.replanning_service import (
    load_revision_inventory,
    database_fingerprint,
)

from dashboard.services.simulation_workspace_service import (
    isolated_operational_database,
)

from dashboard.services.replanning_simulation_service import (
    execute_workspace_python,
)


class HumanGovernanceError(ValueError):
    """Invalid governed review simulation."""


def require(condition, message):

    if not condition:

        raise HumanGovernanceError(message)


REVIEW_SCENARIOS = (
    "AUTHORIZED_APPROVAL",

    "AUTHORIZED_REJECTION",

    "MISSING_ACKNOWLEDGEMENT",

    "PLANNER_APPROVAL",

    "SELF_REVIEW",

    "CROSS_JOURNEY_SCOPE",

    "DELEGATED_AGENT_REVIEW",

    "CONTENT_FINGERPRINT_MISMATCH",
)

REVIEW_SIMULATION_SCRIPT = """
import json
import sqlite3
import sys

from contextlib import closing
from pathlib import Path
from uuid import uuid4
from hashlib import sha256

from src.planning.repository import (
    PlanRepository,
    RepositoryError,
)

from src.governance.principal import (
    PrincipalContext,
    Role,
    Purpose,
    AgentRole,
)

from src.governance.review_authorization import (
    HumanReviewGrant,
    authorize_review,
    authorize_revision,
)

from src.governance.review_contracts import (
    ReviewCommand,
    parse_review_command,
    ReviewContractError,
)

from src.governance.review_service import (
    ReviewService,
)

from src.governance.plan_currency import (
    PlanCurrencyService,
)


directory = Path(sys.argv[1]).resolve()

payload = json.load(sys.stdin)

journey = payload["journey_id"]

revision_id = payload["revision_id"]

scenario = payload["scenario"]

repository = PlanRepository(directory)

service = ReviewService(repository)

currency_service = PlanCurrencyService(repository)

namespace = "DEMO_" + uuid4().hex


def principal(
    identity,
    role,
    scope,
    agent_chain=(),
):

    return PrincipalContext(
        principal_id=identity,
        role=role,
        purpose=Purpose.PLANNING,
        journey_ids=frozenset(scope),
        tools=frozenset({"get_journey"}),
        agent_chain=agent_chain,
    )


reader = principal(
    "dashboard-governance-reader",
    Role.PLANNER,
    {journey},
)


def currency():

    return currency_service.read(
        journey,
        reader,
    ).as_dict()


def snapshot():

    database = directory / "operational-plans.sqlite3"

    with closing(
        sqlite3.connect(
            database.as_uri() + "?mode=ro",
            uri=True,
        )
    ) as connection:

        connection.row_factory = sqlite3.Row

        connection.execute("BEGIN")

        revisions = [
            dict(row)

            for row in connection.execute(
                '''
                SELECT
                    revision_id,
                    journey_id,
                    version,
                    content_sha256,
                    creator,
                    content
                FROM plan_revisions
                ORDER BY revision_id
                '''
            )
        ]

        for row in revisions:

            raw = row.pop("content")

            if sha256(raw).hexdigest() != row["content_sha256"]:

                raise ValueError(
                    "Revision content fingerprint mismatch"
                )

        states = [
            dict(row)

            for row in connection.execute(
                '''
                SELECT *
                FROM plan_state
                ORDER BY revision_id
                '''
            )
        ]

        history = [
            dict(row)

            for row in connection.execute(
                '''
                SELECT *
                FROM review_history
                ORDER BY history_id
                '''
            )
        ]

        requests = [
            dict(row)

            for row in connection.execute(
                '''
                SELECT *
                FROM requests
                ORDER BY request_id
                '''
            )
        ]

        for row in requests:

            for content_field, digest_field in (
                ("request_content", "request_sha256"),
                ("result", "result_sha256"),
            ):

                raw = row.pop(content_field)

                if sha256(raw).hexdigest() != row[digest_field]:

                    raise ValueError(
                        "Request fingerprint mismatch"
                    )

        connection.rollback()

    return {
        "revisions": revisions,

        "states": states,

        "history": history,

        "requests": requests,

        "counts": {
            "plan_revisions": len(revisions),

            "plan_state": len(states),

            "review_history": len(history),

            "requests": len(requests),
        },
    }


revision = repository.get(revision_id)

if revision["journey_id"] != journey:

    raise ValueError(
        "Review journey mismatch"
    )

if revision["status"] != "DRAFT":

    raise ValueError(
        "Review simulation requires an initial draft"
    )

initial_currency = currency()

initial_snapshot = snapshot()

submitter = principal(
    "dashboard-demo-planner",
    Role.PLANNER,
    {journey},
)

submit_grant = HumanReviewGrant(
    principal=submitter,
    actions=frozenset({"SUBMIT"}),
)


def make_command(
    action,
    request_suffix,
    reason,
    acknowledge_unknown=False,
    content_sha256=None,
):

    return ReviewCommand(
        contract_version="1.0.0",

        request_id=namespace + "_" + request_suffix,

        action=action,

        journey_id=journey,

        revision_id=revision_id,

        expected_content_sha256=(
            content_sha256
            if content_sha256 is not None
            else revision["content_sha256"]
        ),

        expected_status=(
            "DRAFT"
            if action == "SUBMIT"
            else "PENDING_REVIEW"
        ),

        reason=reason,

        acknowledge_unknown=acknowledge_unknown,
    )


submit_command = make_command(
    "SUBMIT",
    "SUBMIT",
    "Academic sandbox submission",
)

submit_receipt = service.execute(
    submit_command.model_dump_json(),
    submit_grant,
).model_dump(mode="json")

pending_currency = currency()

pending_snapshot = snapshot()

actor = "dashboard-demo-manager"

role = Role.MANAGER

scope = {journey}

agent_chain = ()

actions = frozenset({
    "APPROVE",
    "REJECT",
})

action = "APPROVE"

acknowledge_unknown = True

content_sha256 = None


if scenario == "AUTHORIZED_REJECTION":

    action = "REJECT"

    acknowledge_unknown = False


elif scenario == "MISSING_ACKNOWLEDGEMENT":

    acknowledge_unknown = False


elif scenario == "PLANNER_APPROVAL":

    actor = "dashboard-demo-planner"

    role = Role.PLANNER

    actions = frozenset({"SUBMIT"})


elif scenario == "SELF_REVIEW":

    actor = revision["creator"]


elif scenario == "CROSS_JOURNEY_SCOPE":

    scope = {"J999"}


elif scenario == "DELEGATED_AGENT_REVIEW":

    agent_chain = (
        AgentRole.COORDINATOR,
    )


elif scenario == "CONTENT_FINGERPRINT_MISMATCH":

    content_sha256 = (
        "0" * 64
        if revision["content_sha256"] != "0" * 64
        else "1" * 64
    )


reviewer = principal(
    actor,
    role,
    scope,
    agent_chain,
)

review_command = make_command(
    action,
    "DECISION",
    payload["reason"],
    acknowledge_unknown,
    content_sha256,
)

receipt = None

replay_receipt = None

denial_reason = None

denial_stage = None

denied_attempt_unchanged = None

grant = None

try:

    grant = HumanReviewGrant(
        principal=reviewer,
        actions=actions,
    )

except ValueError as exc:

    denial_reason = str(exc)

    denial_stage = "HUMAN_GRANT_CONSTRUCTION"


if grant is not None:

    preflight = authorize_review(
        review_command,
        grant,
    ).value

    revision_authorization = authorize_revision(
        review_command,
        grant,
        repository.get(revision_id),
    ).value

    try:

        receipt = service.execute(
            review_command.model_dump_json(),
            grant,
        ).model_dump(mode="json")

    except (
        RepositoryError,
        ReviewContractError,
    ) as exc:

        denial_reason = str(exc)

        denial_stage = "GOVERNED_REVIEW_SERVICE"

else:

    preflight = "INVALID_GRANT"

    revision_authorization = "NOT_EXECUTED"


after_decision = snapshot()

final_currency = currency()

if receipt is None:

    denied_attempt_unchanged = (
        pending_snapshot == after_decision
    )

    if not denied_attempt_unchanged:

        raise ValueError(
            "Denied review changed sandbox state"
        )

    if denial_reason is None:

        raise ValueError(
            "Missing review outcome"
        )

    replay_unchanged = None

else:

    replay_receipt = service.execute(
        review_command.model_dump_json(),
        grant,
    ).model_dump(mode="json")

    after_replay = snapshot()

    replay_unchanged = (
        after_replay == after_decision
    )

    if replay_receipt != receipt:

        raise ValueError(
            "Historical review receipt mismatch"
        )

    if not replay_unchanged:

        raise ValueError(
            "Repeated review changed sandbox state"
        )


if initial_snapshot["revisions"] != after_decision["revisions"]:

    raise ValueError(
        "Review changed immutable plan revisions"
    )


if final_currency["learning_execution_authorized"] is not False:

    raise ValueError(
        "Unexpected learning execution authorization"
    )


if final_currency["assessment_execution_authorized"] is not False:

    raise ValueError(
        "Unexpected assessment execution authorization"
    )


initial_history_ids = {
    row["history_id"]
    for row in initial_snapshot["history"]
}

new_history = [
    row

    for row in after_decision["history"]

    if row["history_id"] not in initial_history_ids
]

print(
    json.dumps(
        {
            "journey_id": journey,

            "revision_id": revision_id,

            "scenario": scenario,

            "reviewer_identity": actor,

            "reviewer_role": role.value,

            "reviewer_scope": sorted(scope),

            "requested_action": action,

            "acknowledge_unknown":
                acknowledge_unknown,

            "preflight_authorization":
                preflight,

            "revision_authorization":
                revision_authorization,

            "initial_currency":
                initial_currency,

            "pending_currency":
                pending_currency,

            "final_currency":
                final_currency,

            "submit_receipt":
                submit_receipt,

            "review_receipt":
                receipt,

            "replay_receipt":
                replay_receipt,

            "outcome": (
                receipt["status"]
                if receipt is not None
                else "DENIED"
            ),

            "denial_reason":
                denial_reason,

            "denial_stage":
                denial_stage,

            "denied_attempt_unchanged":
                denied_attempt_unchanged,

            "replay_unchanged":
                replay_unchanged,

            "initial_counts":
                initial_snapshot["counts"],

            "pending_counts":
                pending_snapshot["counts"],

            "final_counts":
                after_decision["counts"],

            "new_review_history":
                new_history,

            "immutable_revision_content_preserved":
                True,

            "learning_execution_authorized":
                final_currency[
                    "learning_execution_authorized"
                ],

            "assessment_execution_authorized":
                final_currency[
                    "assessment_execution_authorized"
                ],
        },

        allow_nan=False,
    )
)
"""
def simulate_human_review(
    context,
    journey_id,
    scenario,
    reason="Academic governed review simulation",
):

    """Execute a complete review scenario in a temporary sandbox."""

    require(
        scenario in REVIEW_SCENARIOS,
        "Unsupported review simulation scenario.",
    )

    require(
        type(reason) is str
        and 1 <= len(reason) <= 256
        and reason.strip() == reason
        and reason.isprintable(),
        "Review reason must contain 1-256 printable characters.",
    )

    inventory = load_revision_inventory(
        context
    )

    candidates = [
        row

        for row in inventory

        if row["journey_id"] == journey_id
        and row["is_operational"]
    ]

    require(
        bool(candidates),
        "No operational review candidate found.",
    )

    revision = max(
        candidates,
        key=lambda row: row["version"],
    )

    require(
        revision["review_status"] == "DRAFT",
        "Selected operational revision is not a draft.",
    )

    payload = {
        "journey_id":
            journey_id,

        "revision_id":
            revision["revision_id"],

        "scenario":
            scenario,

        "reason":
            reason,
    }

    before = database_fingerprint(
        context
    )

    with isolated_operational_database(
        context
    ) as sandbox:

        execution = execute_workspace_python(
            context,
            [
                "-c",
                REVIEW_SIMULATION_SCRIPT,
                str(sandbox),
            ],

            input_text=json.dumps(
                payload,
                allow_nan=False,
            ),
        )

        result = json.loads(
            execution.stdout
        )

        require(
            result["journey_id"]
            == journey_id,
            "Review response journey mismatch.",
        )

        require(
            result["revision_id"]
            == revision["revision_id"],
            "Review response revision mismatch.",
        )

        require(
            result["scenario"] == scenario,
            "Review scenario correlation mismatch.",
        )

        require(
            result["submit_receipt"]["status"]
            == "PENDING_REVIEW",
            "Draft submission failed.",
        )

        require(
            result[
                "immutable_revision_content_preserved"
            ],
            "Review modified immutable revision content.",
        )

        require(
            result["learning_execution_authorized"]
            is False,

            "Unexpected learning execution authorization.",
        )

        require(
            result["assessment_execution_authorized"]
            is False,

            "Unexpected assessment execution authorization.",
        )

        if result["outcome"] == "DENIED":

            require(
                result["denied_attempt_unchanged"]
                is True,

                "Denied operation changed sandbox state.",
            )

            require(
                result["review_receipt"] is None,
                "Denied operation produced a receipt.",
            )

        else:

            require(
                result["review_receipt"]
                == result["replay_receipt"],

                "Review receipt replay mismatch.",
            )

            require(
                result["replay_unchanged"]
                is True,

                "Review replay changed operational state.",
            )

    after = database_fingerprint(
        context
    )

    require(
        before == after,
        "Authoritative database changed.",
    )

    result.update(
        {
            "execution_mode":
                "ISOLATED_HUMAN_REVIEW_SIMULATION",

            "simulated_identity":
                True,

            "authoritative_database_unchanged":
                True,

            "sandbox_removed":
                not sandbox.exists(),

            "authoritative_review_persisted":
                False,

            "passed":
                True,
        }
    )

    return result

def load_review_history(
    context,
    journey_id=None,
):

    """Read authoritative review history without modifying state."""

    import sqlite3

    from contextlib import closing

    from dashboard.services.replanning_service import (
        get_database_path,
    )

    database = get_database_path(
        context
    )

    with closing(
        sqlite3.connect(
            database.as_uri() + "?mode=ro",
            uri=True,
        )
    ) as connection:

        connection.row_factory = sqlite3.Row

        connection.execute(
            "PRAGMA query_only = ON"
        )

        connection.execute("BEGIN")

        rows = connection.execute(
            """
            SELECT
                h.history_id,
                r.journey_id,
                r.employee_id,
                r.version,
                h.revision_id,
                h.from_status,
                h.to_status,
                h.actor,
                h.role,
                h.reason,
                h.occurred_at,
                h.request_id,
                h.acknowledges_unknown
            FROM review_history AS h
            JOIN plan_revisions AS r
                USING (revision_id)
            WHERE (? IS NULL OR r.journey_id = ?)
            ORDER BY h.history_id
            """,
            (
                journey_id,
                journey_id,
            ),
        ).fetchall()

        result = [
            dict(row)

            for row in rows
        ]

        connection.rollback()

    return result

