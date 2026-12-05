"""Completed and protected learning-work reconciliation.

Evidence declarations are explicitly supplied operational inputs.
They are not inferred from elapsed schedule dates.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
import json
import re

from src.features.publication import canonical, digest

from .capacity_overlay import baseline_calendar
from .events import parse_date, parse_timestamp


WORK_EVIDENCE_VERSION = "1.0.0"

SUPPORTED_KINDS = frozenset({
    "COMPLETED",
    "PROTECTED",
})

SUPPORTED_ROLES = frozenset({
    "MANAGER",
    "L_AND_D",
})

REQUIRED_FIELDS = frozenset({
    "evidence_id",
    "kind",
    "journey_id",
    "employee_id",
    "module_id",
    "baseline_schedule_sha256",
    "week_start",
    "minutes",
    "recorded_at",
    "completed_at",
    "actor",
    "role",
    "evidence_reference",
    "record_version",
})


class WorkEvidenceError(ValueError):
    """Invalid or conflicting learning-work evidence."""


def require(condition, message):
    if not condition:
        raise WorkEvidenceError(message)


@dataclass(frozen=True)
class WorkEvidence:
    """Immutable validated work evidence declaration."""

    content: bytes

    def as_dict(self):
        return json.loads(self.content)

    @property
    def fingerprint(self):
        return digest(self.content)


@dataclass(frozen=True)
class WorkReconciliation:
    """Immutable module-level work reconciliation."""

    content: bytes

    def as_dict(self):
        return json.loads(self.content)

    @property
    def fingerprint(self):
        return digest(self.content)


def validate_work_evidence(payload):
    """Validate the structural evidence contract."""

    require(
        isinstance(payload, dict),
        "Evidence payload must be a dictionary",
    )

    require(
        set(payload) == REQUIRED_FIELDS,
        "Evidence schema mismatch",
    )

    require(
        payload["record_version"]
        == WORK_EVIDENCE_VERSION,
        "Unsupported evidence version",
    )

    for field in (
        "evidence_id",
        "journey_id",
        "employee_id",
        "module_id",
    ):
        value = payload[field]

        require(
            isinstance(value, str)
            and re.fullmatch(
                r"[A-Za-z0-9_-]+", value
            ) is not None,
            f"Invalid {field}",
        )

    require(
        isinstance(payload["kind"], str)
        and payload["kind"] in SUPPORTED_KINDS,
        "Unsupported evidence kind",
    )

    require(
        isinstance(payload["role"], str)
        and payload["role"] in SUPPORTED_ROLES,
        "Unsupported evidence actor role",
    )

    for field in ("actor", "evidence_reference"):
        value = payload[field]

        require(
            isinstance(value, str)
            and bool(value.strip())
            and value == value.strip(),
            f"Invalid {field}",
        )

    fingerprint = payload["baseline_schedule_sha256"]

    require(
        isinstance(fingerprint, str)
        and re.fullmatch(
            r"[a-f0-9]{64}", fingerprint
        ) is not None,
        "Invalid baseline schedule fingerprint",
    )

    minutes = payload["minutes"]

    require(
        type(minutes) is int and minutes > 0,
        "Evidence minutes must be a positive integer",
    )

    week = parse_date(payload["week_start"])

    require(
        week.weekday() == 0,
        "Evidence week must start on Monday",
    )

    recorded = parse_timestamp(
        payload["recorded_at"]
    )

    if payload["kind"] == "COMPLETED":
        require(
            payload["completed_at"] is not None,
            "Completion timestamp required",
        )

        completed = parse_timestamp(
            payload["completed_at"]
        )

        require(
            completed <= recorded,
            "Completion cannot follow evidence recording",
        )

    else:
        require(
            payload["completed_at"] is None,
            "Protected work is not completed work",
        )

    return WorkEvidence(canonical(payload))


def reconcile_work(draft, evidence, *, as_of):
    """Reconcile required, completed and protected work.

    The source schedule is not changed.

    Prerequisite-dependent completed work is rejected in
    this prototype until a signed prerequisite-pass
    evidence contract is available.
    """

    payload, schedule, calendar = baseline_calendar(
        draft
    )

    cutoff = parse_timestamp(
        payload["decision_cutoff"]
    )

    evaluation_time = parse_timestamp(as_of)

    require(
        evaluation_time >= cutoff,
        "Work evaluation precedes decision cutoff",
    )

    local_day = evaluation_time.astimezone(
        cutoff.tzinfo
    ).date()

    module_by_id = {}

    for module in schedule["modules"]:
        module_id = module["module_id"]

        require(
            module_id not in module_by_id,
            "Duplicate selected module",
        )

        required = module["required_minutes"]

        require(
            type(required) is int and required > 0,
            "Invalid required learning minutes",
        )

        module_by_id[module_id] = module

    require(
        sum(
            m["required_minutes"]
            for m in module_by_id.values()
        ) == schedule["required_minutes"],
        "Module effort total mismatch",
    )

    # Validate the allocation envelope against which
    # evidence declarations will be reconciled.
    planned = defaultdict(int)

    for allocation in schedule["allocations"]:
        module_id = allocation["module_id"]
        week = allocation["week_start"]
        minutes = allocation["minutes"]

        require(
            module_id in module_by_id,
            "Allocation references unknown module",
        )

        require(
            week in calendar,
            "Allocation references unknown week",
        )

        require(
            type(minutes) is int and minutes > 0,
            "Invalid allocation minutes",
        )

        planned[(module_id, week)] += minutes

    seen = {}
    seen_references = set()
    accepted = []

    completed = defaultdict(int)
    protected = defaultdict(int)
    claimed = defaultdict(int)
    protected_by_week = defaultdict(int)

    for declaration in evidence:
        require(
            isinstance(declaration, WorkEvidence),
            "Validated WorkEvidence required",
        )

        record = declaration.as_dict()

        checked = validate_work_evidence(record)

        require(
            checked.content == declaration.content,
            "Noncanonical evidence content",
        )

        require(
            record["employee_id"]
            == schedule["employee_id"],
            "Employee identity mismatch",
        )

        require(
            record["journey_id"]
            == schedule["journey_id"],
            "Journey identity mismatch",
        )

        require(
            record["baseline_schedule_sha256"]
            == draft.fingerprint,
            "Baseline schedule fingerprint mismatch",
        )

        recorded = parse_timestamp(
            record["recorded_at"]
        )

        require(
            cutoff <= recorded <= evaluation_time,
            "Evidence not visible at evaluation time",
        )

        evidence_id = record["evidence_id"]

        if evidence_id in seen:
            require(
                seen[evidence_id]
                == declaration.fingerprint,
                "Conflicting evidence ID",
            )

            # Identical evidence must not count twice.
            continue

        require(
            record["evidence_reference"]
            not in seen_references,
            "Duplicate evidence reference",
        )

        module_id = record["module_id"]
        week = record["week_start"]
        minutes = record["minutes"]

        require(
            module_id in module_by_id,
            "Evidence references unknown module",
        )

        key = (module_id, week)

        require(
            key in planned,
            "Evidence references unallocated work",
        )

        require(
            claimed[key] + minutes <= planned[key],
            "Evidence exceeds source allocation",
        )

        module = module_by_id[module_id]

        if record["kind"] == "COMPLETED":
            completion = parse_timestamp(
                record["completed_at"]
            )

            require(
                cutoff <= completion <= evaluation_time,
                "Completion outside evidence window",
            )

            completion_day = completion.astimezone(
                cutoff.tzinfo
            ).date()

            week_day = parse_date(week)

            require(
                week_day <= completion_day
                < week_day + timedelta(days=7),
                "Completion outside allocation week",
            )

            # Learning completion and assessment PASS
            # are not interchangeable.
            # Fail closed for dependent actual work.
            require(
                not module["prerequisite_ids"],
                "Signed prerequisite PASS evidence required",
            )

            completed[module_id] += minutes

        else:
            require(
                parse_date(week) > local_day,
                "Protected work must be in a future week",
            )

            protected[module_id] += minutes
            protected_by_week[week] += minutes

        claimed[key] += minutes

        seen[evidence_id] = declaration.fingerprint

        seen_references.add(
            record["evidence_reference"]
        )

        accepted.append({
            "evidence": record,
            "evidence_sha256":
                declaration.fingerprint,
        })

    modules = []

    # Preserve original selected-module ordering.
    for module_id, module in module_by_id.items():
        demand = module["required_minutes"]
        actual = completed[module_id]
        firm = protected[module_id]

        remaining = demand - actual - firm

        require(
            remaining >= 0,
            "Evidence exceeds required module effort",
        )

        modules.append({
            "module_id": module_id,
            "required_minutes": demand,
            "completed_minutes": actual,
            "protected_minutes": firm,
            "flexible_minutes": remaining,
            "outstanding_minutes": demand - actual,
            "learning_completion_evidenced":
                actual == demand,
            "assessment_pass_inferred": False,
            "prerequisite_ids":
                module["prerequisite_ids"],
        })

    totals = {
        key: sum(m[key] for m in modules)
        for key in (
            "required_minutes",
            "completed_minutes",
            "protected_minutes",
            "flexible_minutes",
            "outstanding_minutes",
        )
    }

    require(
        totals["required_minutes"]
        == totals["completed_minutes"]
        + totals["protected_minutes"]
        + totals["flexible_minutes"],
        "Work conservation failed",
    )

    require(
        totals["outstanding_minutes"]
        == totals["protected_minutes"]
        + totals["flexible_minutes"],
        "Outstanding effort reconciliation failed",
    )

    output = {
        "contract_version":
            WORK_EVIDENCE_VERSION,

        "journey_id": schedule["journey_id"],

        "employee_id": schedule["employee_id"],

        "decision_cutoff":
            payload["decision_cutoff"],

        "as_of": as_of,

        "selection_mode": "SNAPSHOT_REPLAY",

        "baseline_schedule_sha256":
            draft.fingerprint,

        "evidence": sorted(
            accepted,
            key=lambda item:
                item["evidence"]["evidence_id"],
        ),

        "evidence_count": len(accepted),

        "modules": modules,

        "protected_by_week": dict(
            sorted(protected_by_week.items())
        ),

        **totals,

        "unknown_assessment_effort_count":
            schedule["unknown_effort_count"],

        "progress_inferred_from_elapsed_time":
            False,

        "assessment_pass_inferred": False,

        "capacity_reserved": False,

        "evidence_authentication":
            "CALLER_ATTESTED",

        "assessment_execution_authorized":
            False,
    }

    return WorkReconciliation(canonical(output))
