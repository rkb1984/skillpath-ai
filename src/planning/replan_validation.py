"""Independent invariant validation for operational replans.

The validator does not call the remaining-work allocation
algorithm. It verifies a supplied candidate against its
reconstructed input contracts.
"""

from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass
import json

from src.features.publication import canonical, digest

from .events import parse_date, parse_timestamp

from .replanner import ReplanDraft, verify_inputs


VALIDATION_CONTRACT_VERSION = "1.0.0"


class ReplanValidationError(ValueError):
    """A replan violates one or more business invariants."""


def require(condition, message):
    if not condition:
        raise ReplanValidationError(message)


def equal(actual, expected, message):
    """Compare values using canonical serialization.

    Unlike ordinary Python equality, this distinguishes
    JSON booleans from integer quantities.
    """

    require(
        canonical(actual) == canonical(expected),
        message,
    )


def nonnegative_integer(value, field):

    require(
        type(value) is int and value >= 0,
        f"Invalid nonnegative integer: {field}",
    )

    return value


def unique_index(rows, key, description):

    result = {}

    for row in rows:

        value = row[key]

        require(
            value not in result,
            f"Duplicate {description}: {value}",
        )

        result[value] = row

    return result


@dataclass(frozen=True)
class ReplanValidationReport:
    """Immutable successful validation result."""

    content: bytes

    def as_dict(self):
        return json.loads(self.content)

    @property
    def fingerprint(self):
        return digest(self.content)


def validate_replan(draft, overlay, work, candidate):
    """Validate a candidate without generating another plan.

    Valid business infeasibility is permitted.
    Invalid candidate content raises ReplanValidationError.
    """

    require(
        isinstance(candidate, ReplanDraft),
        "ReplanDraft required",
    )

    # Reuse the accepted input-boundary validation.
    # This reconstructs events and evidence, not allocations.
    (
        payload,
        baseline,
        capacity,
        reconciliation,
    ) = verify_inputs(draft, overlay, work)

    result = candidate.as_dict()

    require(
        canonical(result) == candidate.content,
        "Noncanonical replan content",
    )

    checks = []

    # -------------------------------------------------
    # V1 and V2: Identity, provenance and time
    # -------------------------------------------------

    identity = {
        "contract_version": "1.0.0",

        "journey_id": baseline["journey_id"],

        "employee_id": baseline["employee_id"],

        "decision_cutoff": payload["decision_cutoff"],

        "as_of": reconciliation["as_of"],

        "selection_mode": "SNAPSHOT_REPLAY",

        "baseline_schedule_sha256":
            draft.fingerprint,

        "capacity_overlay_sha256":
            overlay.fingerprint,

        "work_reconciliation_sha256":
            work.fingerprint,

        "window_start":
            baseline["window_start"],

        "deadline_exclusive":
            baseline["deadline_exclusive"],

        "coverage_status":
            baseline.get("coverage_status"),

        "status": "OK",
    }

    for key, expected in identity.items():

        equal(
            result[key],
            expected,
            f"Identity or lineage mismatch: {key}",
        )

    checks.append("IDENTITY_AND_LINEAGE")

    cutoff = parse_timestamp(
        payload["decision_cutoff"]
    )

    as_of = parse_timestamp(
        reconciliation["as_of"]
    )

    local_day = as_of.astimezone(
        cutoff.tzinfo
    ).date()

    expected_weeks = unique_index(
        capacity["weeks"],
        "week_start",
        "overlay week",
    )

    weeks = unique_index(
        result["weeks"],
        "week_start",
        "candidate week",
    )

    equal(
        list(weeks),
        list(expected_weeks),
        "Weekly calendar changed",
    )

    expected_modules = unique_index(
        reconciliation["modules"],
        "module_id",
        "reconciled module",
    )

    modules = unique_index(
        result["modules"],
        "module_id",
        "candidate module",
    )

    equal(
        list(modules),
        list(expected_modules),
        "Selected modules or ordering changed",
    )

    module_rank = {
        mid: index
        for index, mid in enumerate(modules)
    }

    checks.append("TEMPORAL_AND_MODULE_SCOPE")

    # -------------------------------------------------
    # V3: Reconstruct expected evidence declarations
    # -------------------------------------------------

    completed = defaultdict(list)
    protected = defaultdict(list)

    for item in reconciliation["evidence"]:

        record = item["evidence"]

        entry = {
            "module_id": record["module_id"],
            "week_start": record["week_start"],
            "minutes": record["minutes"],
            "evidence_id": record["evidence_id"],
            "evidence_sha256":
                item["evidence_sha256"],
        }

        destination = (
            completed
            if record["kind"] == "COMPLETED"
            else protected
        )

        destination[record["module_id"]].append(
            entry
        )

    expected_completed = [
        entry
        for mid in modules
        for entry in sorted(
            completed[mid],
            key=lambda x: x["evidence_id"],
        )
    ]

    equal(
        result["completed_work"],
        expected_completed,
        "Completed evidence changed",
    )

    expected_protected = {}

    for entries in protected.values():

        for entry in entries:

            expected_protected[
                entry["evidence_id"]
            ] = entry

    seen_protected = set()

    flexible_by_module = defaultdict(int)
    flexible_by_week = defaultdict(int)
    protected_by_week = defaultdict(int)

    flexible_weeks = defaultdict(list)
    allocation_weeks = defaultdict(list)

    sequences = defaultdict(list)
    allocation_order = []
    seen_flexible = set()

    for row in result["allocations"]:

        mid = row["module_id"]
        week = row["week_start"]

        require(
            mid in modules,
            "Allocation references unknown module",
        )

        require(
            week in weeks,
            "Allocation references unknown week",
        )

        require(
            parse_date(week) > local_day,
            "Allocation in elapsed or current week",
        )

        minutes = nonnegative_integer(
            row["minutes"],
            "allocation minutes",
        )

        require(
            minutes > 0,
            "Zero-minute allocation",
        )

        require(
            row["conditional_only"] is True,
            "Unconditional allocation not permitted",
        )

        kind = row["allocation_kind"]

        require(
            kind in ("PROTECTED", "FLEXIBLE"),
            "Unsupported allocation kind",
        )

        if kind == "PROTECTED":

            evidence_id = row["evidence_id"]

            require(
                evidence_id in expected_protected,
                "Unknown protected evidence",
            )

            require(
                evidence_id not in seen_protected,
                "Duplicate protected allocation",
            )

            source = expected_protected[evidence_id]

            for key, expected in source.items():

                equal(
                    row[key],
                    expected,
                    "Protected commitment changed",
                )

            equal(
                set_to_list(row),
                sorted(
                    list(source)
                    + [
                        "allocation_kind",
                        "conditional_only",
                        "within_week_sequence",
                    ]
                ),
                "Unexpected protected allocation fields",
            )

            seen_protected.add(evidence_id)

            protected_by_week[week] += minutes

        else:

            equal(
                sorted(row),
                sorted([
                    "module_id",
                    "week_start",
                    "minutes",
                    "allocation_kind",
                    "conditional_only",
                    "within_week_sequence",
                ]),
                "Unexpected flexible allocation fields",
            )

            key = (mid, week)

            require(
                key not in seen_flexible,
                "Duplicate flexible allocation",
            )

            seen_flexible.add(key)

            flexible_by_module[mid] += minutes
            flexible_by_week[week] += minutes

            flexible_weeks[mid].append(week)

        allocation_weeks[mid].append(week)

        sequence = nonnegative_integer(
            row["within_week_sequence"],
            "within-week sequence",
        )

        sequences[week].append(sequence)

        allocation_order.append((
            week,
            module_rank[mid],
            kind,
            row.get("evidence_id", ""),
        ))

    require(
        seen_protected == set(expected_protected),
        "Protected commitment missing",
    )

    equal(
        allocation_order,
        sorted(allocation_order),
        "Noncanonical allocation ordering",
    )

    for sequence in sequences.values():

        equal(
            sequence,
            list(range(1, len(sequence) + 1)),
            "Invalid within-week sequence",
        )

    checks.append("WORK_EVIDENCE_PRESERVATION")

    # -------------------------------------------------
    # V4: Independently reconcile weekly capacity
    # -------------------------------------------------

    expected_exceptions = []

    total_eligible = 0
    total_overload = 0

    for week, original in expected_weeks.items():

        row = weeks[week]

        revised = original[
            "revised_capacity_minutes"
        ]

        eligible = parse_date(week) > local_day

        available = revised if eligible else 0

        firm = protected_by_week[week]
        flexible = flexible_by_week[week]

        flexible_limit = max(
            0, available - firm
        )

        overload = max(
            0, firm - available
        )

        require(
            flexible <= flexible_limit,
            "Weekly flexible capacity exceeded",
        )

        expected_row = {
            "week_start": week,

            "original_capacity_minutes":
                original["original_capacity_minutes"],

            "revised_capacity_minutes": revised,

            "eligible_for_new_work": eligible,

            "eligible_capacity_minutes":
                available,

            "protected_minutes": firm,

            "flexible_allocated_minutes":
                flexible,

            "protected_overload_minutes":
                overload,

            "unused_flexible_capacity_minutes":
                flexible_limit - flexible,
        }

        equal(
            row,
            expected_row,
            f"Weekly capacity reconciliation mismatch: {week}",
        )

        total_eligible += available
        total_overload += overload

        if overload:

            expected_exceptions.append({
                "code": "PROTECTED_CAPACITY_OVERLOAD",
                "week_start": week,
                "minutes": overload,
            })

    checks.append("WEEKLY_FINITE_CAPACITY")

    # -------------------------------------------------
    # V5 and V6: Conservation and prerequisite timing
    # -------------------------------------------------

    verified_modules = {}

    for mid, original in expected_modules.items():

        row = modules[mid]

        for key, expected in original.items():

            equal(
                row[key],
                expected,
                f"Module requirement changed: {mid}:{key}",
            )

        flexible = flexible_by_module[mid]

        unallocated = (
            original["flexible_minutes"]
            - flexible
        )

        require(
            unallocated >= 0,
            f"Module overallocated: {mid}",
        )

        require(
            original["required_minutes"]
            == original["completed_minutes"]
            + original["protected_minutes"]
            + flexible
            + unallocated,
            f"Module effort conservation failed: {mid}",
        )

        prerequisites = original[
            "prerequisite_ids"
        ]

        require(
            all(
                p in verified_modules
                for p in prerequisites
            ),
            "Invalid prerequisite topology",
        )

        parent_rows = [
            verified_modules[p]
            for p in prerequisites
        ]

        blocked = any(
            p["unallocated_minutes"] > 0
            or p["completion_week"] is None
            or p["protected_timing_conflict"]
            for p in parent_rows
        )

        anchors = [
            p["completion_week"]
            for p in parent_rows
            if p["completion_week"] is not None
        ]

        earliest = (
            max(anchors) if anchors else None
        )

        protected_conflicts = []

        for entry in sorted(
            protected[mid],
            key=lambda x: (
                x["week_start"],
                x["evidence_id"],
            ),
        ):

            if (
                blocked
                or (
                    earliest is not None
                    and entry["week_start"] < earliest
                )
            ):

                protected_conflicts.append({
                    "code":
                        "PROTECTED_PREREQUISITE_CONFLICT",

                    "module_id": mid,

                    "week_start":
                        entry["week_start"],

                    "evidence_id":
                        entry["evidence_id"],
                })

        timing_conflict = bool(
            protected_conflicts
        )

        expected_exceptions.extend(
            protected_conflicts
        )

        if blocked or timing_conflict:

            require(
                flexible == 0,
                "Flexible work bypasses prerequisite gate",
            )

        elif earliest is not None:

            require(
                all(
                    week >= earliest
                    for week in flexible_weeks[mid]
                ),
                "Flexible allocation precedes prerequisite",
            )

        observed_weeks = (
            [
                entry["week_start"]
                for entry in completed[mid]
            ]
            + allocation_weeks[mid]
        )

        first_week = (
            min(observed_weeks)
            if observed_weeks else None
        )

        completion_week = (
            max(observed_weeks)
            if observed_weeks
            and unallocated == 0
            and not blocked
            and not timing_conflict
            else None
        )

        expected_row = {
            **original,

            "flexible_allocated_minutes":
                flexible,

            "unallocated_minutes":
                unallocated,

            "first_week":
                first_week,

            "completion_week":
                completion_week,

            "protected_timing_conflict":
                timing_conflict,

            "conditional_only": True,

            "eligible_for_execution": False,
        }

        equal(
            row,
            expected_row,
            f"Module reconciliation mismatch: {mid}",
        )

        verified_modules[mid] = expected_row

        if unallocated:

            expected_exceptions.append({
                "code": (
                    "PREREQUISITE_LEARNING_BLOCKED"
                    if blocked or timing_conflict
                    else "UNALLOCATED_LEARNING_EFFORT"
                ),
                "module_id": mid,
                "minutes": unallocated,
            })

    checks.append("MODULE_EFFORT_CONSERVATION")
    checks.append("PREREQUISITE_TIMING")

    # -------------------------------------------------
    # V7: Preserve evaluation contracts
    # -------------------------------------------------

    expected_milestones = deepcopy(
        baseline.get(
            "module_evaluation_milestones", []
        )
    )

    for milestone in expected_milestones:

        mid = milestone["module_id"]

        milestone.update({
            "earliest_learning_completion_week":
                verified_modules[mid]["completion_week"],

            "scheduled_week": None,

            "timing_status": "PROVISIONAL",

            "eligible_for_execution": False,

            "conditional_planning_allowed": True,
        })

    equal(
        result["module_evaluation_milestones"],
        expected_milestones,
        "Module evaluation contract changed",
    )

    equal(
        result["independent_assessments"],
        baseline.get("independent_assessments", []),
        "Independent assessment contract changed",
    )

    checks.append("EVALUATION_AND_RUBRIC_PRESERVATION")

    # -------------------------------------------------
    # V8: Business status and exception reconciliation
    # -------------------------------------------------

    unallocated = sum(
        m["unallocated_minutes"]
        for m in verified_modules.values()
    )

    flexible = sum(
        flexible_by_module.values()
    )

    firm = reconciliation["protected_minutes"]

    known_conflict = (
        total_overload > 0
        or any(
            m["protected_timing_conflict"]
            for m in verified_modules.values()
        )
    )

    complete = capacity["calendar_complete"]

    unknown_assessment = reconciliation[
        "unknown_assessment_effort_count"
    ]

    if known_conflict:

        learning_status = "CONFLICT"
        feasibility = "INFEASIBLE"

    elif unallocated:

        if complete:

            learning_status = "SHORTAGE"
            feasibility = "INFEASIBLE"

        else:

            learning_status = "UNKNOWN_CAPACITY"
            feasibility = "UNKNOWN"

    else:

        learning_status = "ALLOCATED"

        feasibility = (
            "UNKNOWN"
            if unknown_assessment or not complete
            else "FEASIBLE"
        )

    if baseline.get("coverage_status") == "UNCOVERED":

        feasibility = "INFEASIBLE"

    expected_totals = {
        "required_minutes":
            reconciliation["required_minutes"],

        "completed_minutes":
            reconciliation["completed_minutes"],

        "protected_minutes": firm,

        "outstanding_minutes":
            reconciliation["outstanding_minutes"],

        "flexible_required_minutes":
            reconciliation["flexible_minutes"],

        "flexible_allocated_minutes": flexible,

        "allocated_minutes": firm + flexible,

        "unallocated_minutes": unallocated,

        "revised_capacity_minutes":
            capacity["revised_capacity_minutes"],

        "eligible_capacity_minutes":
            total_eligible,

        "excluded_capacity_minutes":
            capacity["revised_capacity_minutes"]
            - total_eligible,

        "protected_overload_minutes":
            total_overload,

        "unknown_assessment_effort_count":
            unknown_assessment,

        "calendar_complete": complete,

        "missing_calendar_days":
            capacity["missing_calendar_days"],

        "partial_weeks":
            capacity["partial_weeks"],

        "learning_allocation_status":
            learning_status,

        "full_feasibility":
            feasibility,

        "protected_allocations_may_be_infeasible":
            known_conflict,
    }

    for key, expected in expected_totals.items():

        equal(
            result[key],
            expected,
            f"Replan summary mismatch: {key}",
        )

    require(
        result["required_minutes"]
        == result["completed_minutes"]
        + result["allocated_minutes"]
        + result["unallocated_minutes"],
        "Total work conservation failed",
    )

    # Compare exception multisets independently.
    # This detects missing, extra and duplicate exceptions
    # without relying on the generator's append order.

    equal(
        sorted(
            canonical(e).decode("utf-8")
            for e in result["exceptions"]
        ),
        sorted(
            canonical(e).decode("utf-8")
            for e in expected_exceptions
        ),
        "Planning exception mismatch",
    )

    checks.append("FEASIBILITY_AND_EXCEPTIONS")

    # -------------------------------------------------
    # V9: No unauthorized operational claims
    # -------------------------------------------------

    governance = {
        "conditional_only": True,
        "capacity_reserved": False,
        "assessment_pass_inferred": False,
        "eligible_for_execution": False,
        "approval_status": "NOT_PERSISTED",
    }

    for key, expected in governance.items():

        equal(
            result[key],
            expected,
            f"Unauthorized governance change: {key}",
        )

    allowed_fields = (
        set(identity)
        | set(expected_totals)
        | set(governance)
        | {
            "modules",
            "weeks",
            "allocations",
            "completed_work",
            "module_evaluation_milestones",
            "independent_assessments",
            "exceptions",
        }
    )

    require(
        set(result) == allowed_fields,
        "Unexpected replan contract fields",
    )

    checks.append("GOVERNANCE_PRESERVATION")

    report = {
        "contract_version":
            VALIDATION_CONTRACT_VERSION,

        "journey_id":
            result["journey_id"],

        "employee_id":
            result["employee_id"],

        "as_of": result["as_of"],

        "baseline_schedule_sha256":
            draft.fingerprint,

        "capacity_overlay_sha256":
            overlay.fingerprint,

        "work_reconciliation_sha256":
            work.fingerprint,

        "replan_sha256":
            candidate.fingerprint,

        "validation_status": "VALID",

        "checks": checks,

        "check_count": len(checks),

        "learning_allocation_status":
            learning_status,

        "full_feasibility":
            feasibility,

        "unallocated_minutes":
            unallocated,

        "protected_overload_minutes":
            total_overload,

        "approval_granted": False,

        "allocation_algorithm_reexecuted": False,

        "optimality_certified": False,
    }

    return ReplanValidationReport(
        canonical(report)
    )


def set_to_list(mapping):
    """Return deterministic mapping field names."""

    return sorted(mapping)
