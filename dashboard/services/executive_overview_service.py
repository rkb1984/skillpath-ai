"""Read-only executive projections for SkillPath AI."""

import json

from hashlib import sha256
from math import isclose

from dashboard.services.runtime_context import (
    load_runtime_context,
)

from dashboard.services.quality_service import (
    load_quality_summary,
    load_dataset_reconciliation,
    load_pending_features,
)

from dashboard.services.feature_store_service import (
    load_manifest,
    load_registry,
    load_canonical_family,
    load_recorded_audit,
)

from dashboard.services.learning_planner_service import (
    load_journey_inventory,
    build_gap_records,
    build_workload_summary,
)

from dashboard.services.replanning_service import (
    load_revision_inventory,
    load_replanning_cases,
    build_portfolio_impact,
    database_fingerprint,
)

from dashboard.services.assessment_service import (
    load_assessment_inventory,
    build_portfolio_assessment_summary,
)

from dashboard.services.replanning_simulation_service import (
    inspect_governed_currency,
)

from dashboard.services.human_governance_service import (
    load_review_history,
)


class ExecutiveOverviewError(ValueError):
    """Inconsistent executive reporting data."""


def require(condition, message):
    if not condition:
        raise ExecutiveOverviewError(message)


def ratio(numerator, denominator):
    return (
        numerator / denominator
        if denominator > 0
        else None
    )


def equal_quantity(left, right):
    return isclose(
        left,
        right,
        rel_tol=0,
        abs_tol=1e-8,
    )


def read_json(path):
    return json.loads(
        path.read_text(encoding="utf-8")
    )


def unique_index(records, key):
    result = {}

    for record in records:
        identity = record[key]

        require(
            identity not in result,
            f"Duplicate reporting identity: {identity}",
        )

        result[identity] = record

    return result


def verify_canonical_fingerprints(context, manifest):
    """Check current canonical files against the manifest."""

    for filename, expected in manifest["files"].items():

        path = context.feature_directory / filename

        require(
            path.resolve().parent
            == context.feature_directory.resolve(),
            f"Invalid canonical artifact path: {filename}",
        )

        require(
            path.is_file(),
            f"Missing canonical artifact: {filename}",
        )

        actual = sha256(path.read_bytes()).hexdigest()

        require(
            actual == expected,
            f"Canonical artifact fingerprint mismatch: {filename}",
        )

    return len(manifest["files"])

def build_data_health(context):
    """Aggregate validated quality and feature inventories."""

    quality = load_quality_summary(context)
    datasets = load_dataset_reconciliation(context)
    pending = load_pending_features(context)

    manifest = load_manifest(context)
    registry = load_registry(context)
    audit = load_recorded_audit(context)

    verified_files = verify_canonical_fingerprints(
        context,
        manifest,
    )

    require(
        quality.input_records
        == quality.accepted_records
        + quality.quarantined_records
        + quality.deferred_records,
        "Quality record conservation failed.",
    )

    counts = manifest["counts"]

    require(
        set(counts) == set(registry),
        "Feature registry inventory mismatch.",
    )

    require(
        audit["status"] == "PASS",
        "Recorded feature audit did not pass.",
    )

    require(
        audit["feature_release_id"]
        == context.feature_release_id,
        "Feature audit release mismatch.",
    )

    require(
        audit["decision_cutoff"]
        == context.decision_cutoff,
        "Feature audit cutoff mismatch.",
    )

    require(
        set(audit["families"]) == set(counts),
        "Feature audit family inventory mismatch.",
    )

    for family, count in counts.items():

        require(
            audit["families"][family]["records"] == count,
            f"Feature audit count mismatch: {family}",
        )

        require(
            audit["families"][family]["fields"]
            == len(registry[family]["fields"]),
            f"Feature audit field mismatch: {family}",
        )

        require(
            audit["families"][family]["status"] == "PASS",
            f"Recorded family audit failed: {family}",
        )

    total_records = sum(counts.values())

    total_fields = sum(
        len(item["fields"])
        for item in registry.values()
    )

    require(
        audit["total_records"] == total_records,
        "Total feature record mismatch.",
    )

    require(
        audit["registered_fields"] == total_fields,
        "Total registered field mismatch.",
    )

    require(
        len(pending) == counts["pending"],
        "Pending feature inventory mismatch.",
    )

    return {
        "quality_status": quality.status,
        "quality_version": quality.quality_version,
        "structured_datasets": len(datasets),
        "input_records": quality.input_records,
        "accepted_records": quality.accepted_records,
        "quarantined_records": quality.quarantined_records,
        "deferred_records": quality.deferred_records,
        "pending_review_records": quality.pending_review_records,
        "sanitized_documents": quality.sanitized_documents,
        "acceptance_ratio": ratio(
            quality.accepted_records,
            quality.input_records,
        ),
        "pending_feature_requests": len(pending),
        "feature_family_count": len(counts),
        "feature_record_count": total_records,
        "registered_field_count": total_fields,
        "recorded_feature_audit_status": audit["status"],
        "recorded_audit_protected_files": audit["protected_files"],
        "fresh_canonical_files_verified": verified_files,
        "dataset_records": datasets,
        "feature_family_counts": counts,
        "pending_requirements": pending,
    }


def build_journey_readiness(context):
    """Project the complete planning population."""

    journeys = load_journey_inventory(context)

    unique_index(journeys, "journey_id")

    actionable = [
        row for row in journeys
        if row["planning_status"] == "READY_FOR_REVIEW"
    ]

    blocked = [
        row for row in journeys
        if row["planning_status"] == "BLOCKED"
    ]

    require(
        len(actionable) + len(blocked) == len(journeys),
        "Unsupported planning eligibility state.",
    )

    return {
        "total_journeys": len(journeys),
        "actionable_journeys": len(actionable),
        "blocked_journeys": len(blocked),
        "actionable_ratio": ratio(
            len(actionable),
            len(journeys),
        ),
        "blocked_ratio": ratio(
            len(blocked),
            len(journeys),
        ),
        "actionable_ids": sorted(
            row["journey_id"]
            for row in actionable
        ),
        "blocked_ids": sorted(
            row["journey_id"]
            for row in blocked
        ),
        "journeys": journeys,
    }

def build_competency_readiness(context):
    """Aggregate published competency uncertainty bounds."""

    summaries = load_canonical_family(
        context,
        "target_summaries",
    )

    journey_contexts = load_canonical_family(
        context,
        "journey_contexts",
    )

    index = unique_index(
        journey_contexts,
        "journey_id",
    )

    unique_index(summaries, "journey_id")

    require(
        {row["journey_id"] for row in summaries}
        == set(index),
        "Competency summary population mismatch.",
    )

    records = []

    for summary in summaries:

        journey = index[summary["journey_id"]]

        require(
            summary == journey["target_summary"],
            "Embedded competency summary mismatch.",
        )

        require(
            summary["employee_id"] == journey["employee_id"],
            "Competency employee mismatch.",
        )

        require(
            summary["required_skills"]
            == summary["observed_skills"]
            + summary["unknown_skills"],
            "Required competency count mismatch.",
        )

        require(
            summary["observed_skills"]
            == summary["development_gap_count"]
            + summary["strength_count"],
            "Observed competency classification mismatch.",
        )

        weight = summary["total_weight"]
        observed = summary["observed_weight"]

        require(
            0 <= observed <= weight,
            "Invalid competency importance weights.",
        )

        require(
            weight > 0,
            "Competency summary has no importance weight.",
        )

        require(
            equal_quantity(
                summary["weighted_coverage"],
                observed / weight,
            ),
            "Weighted competency coverage mismatch.",
        )

        require(
            0 <= summary["attainment_lower"]
            <= summary["attainment_upper"]
            <= 1,
            "Invalid competency attainment bounds.",
        )

        if summary["unknown_skills"] > 0:

            require(
                summary["complete_evidence_attainment"] is None,
                "Unknown evidence incorrectly treated as complete.",
            )

        records.append({
            **summary,
            "journey_type": journey["journey_type"],
            "target_role_id": journey["target_role_id"],
            "target_date": journey["target_date"],
        })

    count_fields = (
        "required_skills",
        "observed_skills",
        "unknown_skills",
        "development_gap_count",
        "strength_count",
        "observed_weight",
        "total_weight",
    )

    result = {
        field: sum(row[field] for row in records)
        for field in count_fields
    }

    weight = result["total_weight"]

    result.update({
        "journey_count": len(records),

        "weighted_coverage": ratio(
            result["observed_weight"],
            weight,
        ),

        "attainment_lower": ratio(
            sum(
                row["attainment_lower"] * row["total_weight"]
                for row in records
            ),
            weight,
        ),

        "attainment_upper": ratio(
            sum(
                row["attainment_upper"] * row["total_weight"]
                for row in records
            ),
            weight,
        ),

        "complete_evidence_journeys": sum(
            row["unknown_skills"] == 0
            for row in records
        ),

        "aggregation_policy":
            "IMPORTANCE_WEIGHTED_JOURNEY_ATTAINMENT",

        "journeys": sorted(
            records,
            key=lambda row: row["journey_id"],
        ),
    })

    return result

def build_baseline_learning(inventory):
    """Read original baseline recommendations and schedules."""

    baselines = [
        row for row in inventory
        if row["version"] == 1
        and not row["is_operational"]
    ]

    unique_index(baselines, "journey_id")

    records = []
    skill_gaps = []

    for revision in baselines:

        content = revision["content"]

        payload = {
            "planning_input": content["input"],
            "recommendation": content["recommendation"],
            "evaluation": content["evaluation"],
        }

        workload = build_workload_summary(payload)

        decision = content["recommendation"]["decision"]

        schedule = content["schedule"]["schedule"]

        required = schedule["required_minutes"]
        allocated = schedule["allocated_minutes"]
        unallocated = schedule["unallocated_minutes"]
        capacity = schedule["known_capacity_minutes"]

        require(
            required == allocated + unallocated,
            "Baseline workload conservation failed.",
        )

        require(
            equal_quantity(
                required / 60,
                workload["learning_hours"],
            ),
            "Recommendation and schedule effort mismatch.",
        )

        require(
            equal_quantity(
                sum(
                    row["duration_hours"]
                    for row in decision["selected_modules"]
                ),
                workload["learning_hours"],
            ),
            "Module workload total mismatch.",
        )

        require(
            workload["reference_matches"],
            "Persisted recommendation reference mismatch.",
        )

        records.append({
            "journey_id": revision["journey_id"],
            "employee_id": revision["employee_id"],
            "revision_id": revision["revision_id"],
            "review_status": revision["review_status"],
            "required_hours": required / 60,
            "allocated_hours": allocated / 60,
            "unallocated_hours": unallocated / 60,
            "capacity_hours": capacity / 60,
            "selected_modules": workload["selected_modules"],
            "coverage_status": decision["coverage_status"],
            "coverage_ratio": decision["coverage_ratio"],
            "development_requirements": len(
                decision["development_requirements"]
            ),
            "unknown_effort_count": workload["unknown_effort_count"],
            "assessment_hours_included":
                workload["assessment_hours_included"],
            "full_feasibility": schedule["full_feasibility"],
        })

        for gap in build_gap_records(payload):

            skill_gaps.append({
                "journey_id": revision["journey_id"],
                "employee_id": revision["employee_id"],
                **gap,
            })

    fields = (
        "required_hours",
        "allocated_hours",
        "unallocated_hours",
        "capacity_hours",
        "selected_modules",
        "development_requirements",
        "unknown_effort_count",
    )

    result = {
        field: sum(row[field] for row in records)
        for field in fields
    }

    result.update({
        "journey_count": len(records),

        "allocation_ratio": ratio(
            result["allocated_hours"],
            result["required_hours"],
        ),

        "capacity_utilization": ratio(
            result["allocated_hours"],
            result["capacity_hours"],
        ),

        "assessment_hours_included": False,

        "journeys": records,

        "skill_gaps": skill_gaps,
    })

    return result

def build_operational_portfolio(context):
    """Aggregate the latest persisted operational candidate per journey."""

    cases = load_replanning_cases(context)

    latest = {}

    for case in cases:

        journey_id = case["journey_id"]

        version = case["revised_revision"]["version"]

        existing = latest.get(journey_id)

        if existing is None:
            latest[journey_id] = case

        elif version > existing["revised_revision"]["version"]:
            latest[journey_id] = case

        elif version == existing["revised_revision"]["version"]:
            raise ExecutiveOverviewError(
                "Ambiguous operational candidate version."
            )

    selected = [
        latest[journey_id]
        for journey_id in sorted(latest)
    ]

    portfolio = build_portfolio_impact(selected)

    portfolio["selection_policy"] = (
        "LATEST_OPERATIONAL_CANDIDATE_PER_JOURNEY"
    )

    portfolio["case_count"] = len(cases)

    portfolio["comparison_count"] = len(selected)

    portfolio["after_accounted_workload_ratio"] = ratio(
        portfolio["after_allocated_hours"]
        + portfolio["completed_hours"],
        portfolio["required_hours"],
    )

    return portfolio

def build_governance_exposure(context, journey_ids):
    """Read governed currency without executing review decisions."""

    records = []

    for journey_id in sorted(journey_ids):

        result = inspect_governed_currency(
            context,
            journey_id,
        )

        require(
            result["record_counts_unchanged"],
            "Governance inspection modified record counts.",
        )

        require(
            result["sandbox_removed"],
            "Governance inspection sandbox was not removed.",
        )

        projection = result["projection"]

        require(
            projection["journey_id"] == journey_id,
            "Governance journey mismatch.",
        )

        require(
            projection["read_consistency"]
            == "SINGLE_SQLITE_TRANSACTION",
            "Governance consistency contract mismatch.",
        )

        latest = projection["latest_revision"]

        approved = projection[
            "effective_approved_revision"
        ]

        records.append({
            "journey_id": journey_id,

            "employee_id": projection["employee_id"],

            "classification": projection["classification"],

            "latest_revision_id": latest["revision_id"],

            "latest_revision_version": latest["version"],

            "latest_review_status": latest["review_status"],

            "latest_full_feasibility": latest["full_feasibility"],

            "effective_approved_revision_id": (
                approved["revision_id"]
                if approved else None
            ),

            "effective_approved_version": (
                approved["version"]
                if approved else None
            ),

            "approval_event_aligned":
                projection["approval_event_aligned"],

            "events_missing_from_approval":
                projection["events_missing_from_approval"],

            "management_intervention_required":
                projection["management_intervention_required"],

            "learning_execution_authorized":
                projection["learning_execution_authorized"],

            "assessment_execution_authorized":
                projection["assessment_execution_authorized"],

            "alerts": projection["alerts"],
        })

    unique_index(records, "journey_id")

    return {
        "journey_count": len(records),

        "latest_draft_revisions": sum(
            row["latest_review_status"] == "DRAFT"
            for row in records
        ),

        "effective_approved_revisions": sum(
            row["effective_approved_version"] is not None
            for row in records
        ),

        "outdated_approvals": sum(
            row["classification"] == "APPROVED_EVENT_OUTDATED"
            for row in records
        ),

        "event_aligned_approvals": sum(
            row["classification"] == "APPROVED_EVENT_ALIGNED"
            for row in records
        ),

        "journeys_without_approval": sum(
            row["effective_approved_version"] is None
            for row in records
        ),

        "management_intervention_journeys": sum(
            row["management_intervention_required"]
            for row in records
        ),

        "learning_execution_authorized": sum(
            row["learning_execution_authorized"]
            for row in records
        ),

        "assessment_execution_authorized": sum(
            row["assessment_execution_authorized"]
            for row in records
        ),

        "authoritative_review_history_count": len(
            load_review_history(context)
        ),

        "inspection_mode":
            "GOVERNED_READ_OF_AUTHORITATIVE_SNAPSHOT",

        "journeys": records,
    }

def build_system_health(context):
    """Project recorded pipeline and event-processing evidence."""

    current = load_runtime_context(context.run_directory)

    require(
        current == context,
        "Active runtime context differs from pipeline report.",
    )

    report = read_json(context.report_path)

    monitoring = read_json(
        context.logs_directory / "12_monitoring.stdout"
    )

    require(
        monitoring == report["monitoring"],
        "Recorded monitoring artifact mismatch.",
    )

    stages = report["stages"]

    successful = sum(
        row["status"] == "SUCCESS"
        and row["return_code"] == 0
        for row in stages
    )

    require(
        successful == len(stages),
        "Pipeline stage success mismatch.",
    )

    require(
        equal_quantity(
            sum(
                row["duration_seconds"]
                for row in stages
            ),
            report["total_stage_seconds"],
        ),
        "Recorded pipeline duration mismatch.",
    )

    require(
        monitoring["total_deliveries"]
        == monitoring["successful_receipts"]
        + monitoring["failed_or_unconfirmed"],
        "Event delivery reconciliation failed.",
    )

    success_ratio = ratio(
        monitoring["successful_receipts"],
        monitoring["total_deliveries"],
    )

    if success_ratio is not None:

        require(
            isclose(
                monitoring["success_rate_pct"],
                success_ratio * 100,
                rel_tol=0,
                abs_tol=0.01,
            ),
            "Event success rate mismatch.",
        )

    return {
        "pipeline_status": report["status"],
        "pipeline_stages": len(stages),
        "successful_stages": successful,
        "stage_success_ratio": ratio(
            successful,
            len(stages),
        ),
        "total_stage_seconds": report["total_stage_seconds"],
        "started_at": report["started_at"],
        "finished_at": report["finished_at"],
        "llm_required": report["llm_required"],
        "recorded_monitoring": monitoring,
        "event_success_ratio": success_ratio,
        "stages": stages,
        "measurement_scope": "RECORDED_PIPELINE_EXECUTION",
    }


def build_decision_lineage(context, inventory):
    """Expose traceability without duplicating decision payloads."""

    manifest = load_manifest(context)

    revisions = []

    for row in inventory:

        revisions.append({
            "journey_id": row["journey_id"],
            "employee_id": row["employee_id"],
            "revision_id": row["revision_id"],
            "parent_id": row["parent_id"],
            "version": row["version"],
            "review_status": row["review_status"],
            "content_sha256": row["content_sha256"],
            "is_operational": row["is_operational"],
        })

    return {
        "run_id": context.run_directory.name,
        "source_commit": context.source_commit,
        "decision_cutoff": context.decision_cutoff,
        "bronze_snapshot_id": context.bronze_snapshot_id,
        "quality_run_id": context.quality_run_id,
        "storage_release_id": context.storage_release_id,
        "feature_release_id": context.feature_release_id,
        "feature_lineage": manifest["metadata"]["lineage"],
        "feature_versions": manifest["metadata"]["versions"],
        "feature_parameters": manifest["metadata"]["parameters"],
        "revision_count": len(revisions),
        "revisions": revisions,
    }

def reconcile_executive_model(model):
    """Validate consistency between executive domain projections."""

    readiness = model["readiness"]
    competency = model["competency"]
    baseline = model["baseline"]
    operational = model["operational"]
    assessment = model["assessment"]
    governance = model["governance"]
    health = model["data_health"]
    system = model["system_health"]
    lineage = model["lineage"]

    monitoring = system["recorded_monitoring"]

    checks = []

    def check(name, condition):

        require(
            condition,
            f"Executive reconciliation failed: {name}",
        )

        checks.append({
            "control": name,
            "status": "PASS",
        })

    actionable = set(readiness["actionable_ids"])

    for name, section in (
        ("competency", competency),
        ("baseline", baseline),
        ("operational", operational),
        ("assessment", assessment),
        ("governance", governance),
    ):

        index = unique_index(
            section["journeys"],
            "journey_id",
        )

        check(
            f"{name}_population",
            set(index) == actionable,
        )

    check(
        "blocked_journeys_not_actionable",
        not actionable.intersection(
            readiness["blocked_ids"]
        ),
    )

    check(
        "required_workload_parity",
        equal_quantity(
            baseline["required_hours"],
            operational["required_hours"],
        ),
    )

    check(
        "baseline_capacity_parity",
        equal_quantity(
            baseline["capacity_hours"],
            operational["original_capacity_hours"],
        ),
    )

    check(
        "baseline_allocation_parity",
        equal_quantity(
            baseline["allocated_hours"],
            operational["before_allocated_hours"],
        ),
    )

    check(
        "baseline_shortage_parity",
        equal_quantity(
            baseline["unallocated_hours"],
            operational["before_unallocated_hours"],
        ),
    )

    check(
        "baseline_workload_conservation",
        equal_quantity(
            baseline["required_hours"],
            baseline["allocated_hours"]
            + baseline["unallocated_hours"],
        ),
    )

    check(
        "revised_workload_conservation",
        equal_quantity(
            operational["required_hours"],
            operational["completed_hours"]
            + operational["after_allocated_hours"]
            + operational["after_unallocated_hours"],
        ),
    )

    check(
        "calendar_capacity_change",
        equal_quantity(
            operational["original_capacity_hours"]
            + operational["capacity_delta_hours"],
            operational["revised_capacity_hours"],
        ),
    )

    check(
        "eligible_capacity_conservation",
        equal_quantity(
            operational["revised_capacity_hours"],
            operational["eligible_capacity_hours"]
            + operational["excluded_capacity_hours"],
        ),
    )

    check(
        "learning_module_evaluation_parity",
        baseline["selected_modules"]
        == assessment["module_evaluations"],
    )

    check(
        "development_requirement_parity",
        baseline["development_requirements"]
        == competency["development_gap_count"],
    )

    check(
        "diagnostic_requirement_parity",
        competency["unknown_skills"]
        == assessment["independent_assessments"],
    )

    check(
        "assessment_effort_parity",
        baseline["unknown_effort_count"]
        == assessment["unknown_effort_count"],
    )

    check(
        "monitoring_shortage_parity",
        equal_quantity(
            monitoring["unallocated_learning_hours"],
            operational["after_unallocated_hours"],
        ),
    )

    check(
        "monitoring_infeasible_plan_parity",
        monitoring["infeasible_plans"]
        == operational["infeasible_journeys"],
    )

    check(
        "monitoring_unknown_feasibility_parity",
        monitoring["unknown_feasibility_plans"]
        == operational["unknown_feasibility_journeys"],
    )

    check(
        "monitoring_event_inventory_parity",
        monitoring["unique_confirmed_events"]
        == operational["unique_event_count"],
    )

    check(
        "quality_record_conservation",
        health["input_records"]
        == health["accepted_records"]
        + health["quarantined_records"]
        + health["deferred_records"],
    )

    check(
        "approval_population_reconciliation",
        governance["effective_approved_revisions"]
        + governance["journeys_without_approval"]
        == governance["journey_count"],
    )

    check(
        "latest_candidate_population",
        governance["journey_count"]
        == readiness["actionable_journeys"],
    )

    revisions = unique_index(
        lineage["revisions"],
        "revision_id",
    )

    operations = unique_index(
        operational["journeys"],
        "journey_id",
    )

    baseline_index = unique_index(
        baseline["journeys"],
        "journey_id",
    )

    assessment_index = unique_index(
        assessment["journeys"],
        "journey_id",
    )

    competency_index = unique_index(
        competency["journeys"],
        "journey_id",
    )

    for row in governance["journeys"]:

        journey_id = row["journey_id"]

        candidate = operations[journey_id]
        original = baseline_index[journey_id]
        evaluation = assessment_index[journey_id]
        skills = competency_index[journey_id]

        latest = revisions[row["latest_revision_id"]]

        check(
            f"{journey_id}_employee_identity",
            latest["employee_id"]
            == candidate["employee_id"]
            == original["employee_id"]
            == skills["employee_id"]
            == evaluation["employee_id"]
            == row["employee_id"],
        )

        check(
            f"{journey_id}_latest_revision_binding",
            latest["revision_id"]
            == candidate["revised_revision_id"]
            == evaluation["revision_id"],
        )

        check(
            f"{journey_id}_baseline_revision_binding",
            original["revision_id"]
            == candidate["baseline_revision_id"],
        )

        check(
            f"{journey_id}_review_status_parity",
            latest["review_status"]
            == row["latest_review_status"]
            == candidate["revised_review_status"]
            == evaluation["plan_review_status"],
        )

        check(
            f"{journey_id}_feasibility_parity",
            row["latest_full_feasibility"]
            == candidate["after_full_feasibility"],
        )

        check(
            f"{journey_id}_assessment_effort_parity",
            evaluation["unknown_effort_count"]
            == candidate["unknown_assessment_effort_count"]
            == original["unknown_effort_count"],
        )

        check(
            f"{journey_id}_required_workload",
            equal_quantity(
                original["required_hours"],
                candidate["required_hours"],
            ),
        )

        check(
            f"{journey_id}_diagnostic_requirement_parity",
            skills["unknown_skills"]
            == evaluation["independent_assessments"],
        )

        approved_id = row["effective_approved_revision_id"]

        if approved_id is not None:

            approved = revisions[approved_id]

            check(
                f"{journey_id}_effective_approval_binding",
                approved["journey_id"] == journey_id
                and approved["review_status"] == "APPROVED",
            )

    return {
        "status": "PASS",
        "check_count": len(checks),
        "checks": checks,
    }

EXCEPTION_POLICY_VERSION = "1.0.0"

SEVERITY_ORDER = {
    "CRITICAL": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "LOW": 3,
}


def build_management_exceptions(model):
    """Apply an explicit dashboard-only exception reporting policy."""

    records = []

    release = model["lineage"]["feature_release_id"]

    def add(
        scope,
        category,
        severity,
        code,
        impact,
        intervention,
        source,
        revision_id=None,
        evidence=None,
    ):

        records.append({
            "exception_id": f"{scope}:{code}",
            "journey_id": scope,
            "category": category,
            "severity": severity,
            "exception_code": code,
            "business_impact": impact,
            "recommended_intervention": intervention,
            "source_component": source,
            "revision_id": revision_id,
            "feature_release_id": release,
            "evidence": evidence,
            "requires_management_attention": True,
            "reporting_policy_version": EXCEPTION_POLICY_VERSION,
        })

    for row in model["readiness"]["journeys"]:

        if row["planning_status"] == "BLOCKED":

            add(
                row["journey_id"],
                "DATA_READINESS",
                "HIGH",
                "BLOCKED_JOURNEY",
                "Journey unavailable for learning planning.",
                "Resolve journey validity and approved evidence issues.",
                "Data Quality",
                evidence=row["reason_codes"],
            )

    for row in model["operational"]["journeys"]:

        if row["after_full_feasibility"] == "INFEASIBLE":

            add(
                row["journey_id"],
                "SCHEDULE_FEASIBILITY",
                "CRITICAL",
                "INFEASIBLE_LEARNING_PLAN",
                (
                    f'{row["after_unallocated_hours"]:.1f} '
                    "hours of required learning remain unallocated."
                ),
                "Review learning capacity, workload and target deadline.",
                "Dynamic Replanning",
                row["revised_revision_id"],
                evidence={
                    "shortage_hours": row["after_unallocated_hours"],
                    "event_ids": row["event_ids"],
                    "as_of": row["as_of"],
                },
            )

    for row in model["governance"]["journeys"]:

        if row["classification"] == "APPROVED_EVENT_OUTDATED":

            add(
                row["journey_id"],
                "APPROVAL_CURRENCY",
                "HIGH",
                "OUTDATED_APPROVED_PLAN",
                "Effective approval does not incorporate consumed events.",
                "Review the latest operational candidate.",
                "Assessment & Governance",
                row["latest_revision_id"],
                evidence=row["events_missing_from_approval"],
            )

        elif row["classification"] == "NO_APPROVED_PLAN":

            add(
                row["journey_id"],
                "APPROVAL_CURRENCY",
                "HIGH",
                "NO_APPROVED_PLAN",
                "No effective approved learning plan exists.",
                "Resolve outstanding feasibility and review requirements.",
                "Assessment & Governance",
                row["latest_revision_id"],
                evidence=row["alerts"],
            )

        elif row["management_intervention_required"]:

            add(
                row["journey_id"],
                "APPROVAL_CURRENCY",
                "HIGH",
                "GOVERNANCE_INTERVENTION_REQUIRED",
                "Governed currency requires management attention.",
                "Inspect current governance alerts.",
                "Assessment & Governance",
                row["latest_revision_id"],
                evidence=row["alerts"],
            )

    assessment = model["assessment"]

    if assessment["unknown_effort_count"] > 0:

        add(
            "PORTFOLIO",
            "ASSESSMENT_READINESS",
            "HIGH",
            "UNKNOWN_ASSESSMENT_EFFORT",
            (
                f'{assessment["unknown_effort_count"]} '
                "assessment activities have unknown duration."
            ),
            "Establish approved assessment effort and reviewer arrangements.",
            "Assessment & Governance",
            evidence=assessment["unknown_effort_count"],
        )

    if assessment["independent_assessments"] > 0:

        add(
            "PORTFOLIO",
            "COMPETENCY_EVIDENCE",
            "MEDIUM",
            "DIAGNOSTIC_DESIGN_REQUIRED",
            (
                f'{assessment["independent_assessments"]} '
                "independent competency diagnostics remain unresolved."
            ),
            "Develop approved independent assessment specifications.",
            "Assessment & Governance",
            evidence=assessment["independent_assessments"],
        )

    unique_index(records, "exception_id")

    return sorted(
        records,
        key=lambda row: (
            SEVERITY_ORDER[row["severity"]],
            row["journey_id"],
            row["exception_code"],
        ),
    )

def build_executive_scorecard(model):

    readiness = model["readiness"]
    operational = model["operational"]
    governance = model["governance"]

    attention = {
        row["journey_id"]
        for row in model["exceptions"]
        if row["journey_id"] != "PORTFOLIO"
    }

    return {
        "total_journeys": readiness["total_journeys"],
        "actionable_journeys": readiness["actionable_journeys"],
        "blocked_journeys": readiness["blocked_journeys"],
        "actionable_ratio": readiness["actionable_ratio"],

        "required_learning_hours": operational["required_hours"],

        "baseline_allocated_hours":
            operational["before_allocated_hours"],

        "revised_allocated_hours":
            operational["after_allocated_hours"],

        "revised_shortage_hours":
            operational["after_unallocated_hours"],

        "revised_allocation_ratio":
            operational["after_allocation_ratio"],

        "capacity_loss_hours":
            -operational["capacity_delta_hours"],

        "shortage_increase_hours":
            operational["unallocated_delta_hours"],

        "weighted_evidence_coverage":
            model["competency"]["weighted_coverage"],

        "unknown_assessment_effort":
            model["assessment"]["unknown_effort_count"],

        "governance_intervention_journeys":
            governance["management_intervention_journeys"],

        "journeys_requiring_attention": len(attention),

        "event_aligned_approvals":
            governance["event_aligned_approvals"],

        "management_exception_count":
            len(model["exceptions"]),

        "critical_exception_count": sum(
            row["severity"] == "CRITICAL"
            for row in model["exceptions"]
        ),
    }


def load_executive_overview(context):
    """Build and reconcile the complete executive read model."""

    before = database_fingerprint(context)

    inventory = load_revision_inventory(context)

    readiness = build_journey_readiness(context)

    model = {
        "contract_version": "1.0.0",

        "readiness": readiness,

        "data_health": build_data_health(context),

        "competency": build_competency_readiness(context),

        "baseline": build_baseline_learning(inventory),

        "operational": build_operational_portfolio(context),

        "assessment": build_portfolio_assessment_summary(
            load_assessment_inventory(context)
        ),

        "governance": build_governance_exposure(
            context,
            readiness["actionable_ids"],
        ),

        "system_health": build_system_health(context),

        "lineage": build_decision_lineage(
            context,
            inventory,
        ),
    }

    model["reconciliation"] = reconcile_executive_model(
        model
    )

    model["exceptions"] = build_management_exceptions(
        model
    )

    model["scorecard"] = build_executive_scorecard(
        model
    )

    after = database_fingerprint(context)

    require(
        before == after,
        "Authoritative database changed during executive aggregation.",
    )

    model["integrity"] = {
        "authoritative_database_unchanged": True,
        "database_sha256": after,
        "reporting_mode": "READ_ONLY_PERSISTED_DECISIONS",
        "recommendations_reexecuted": False,
        "schedules_reexecuted": False,
        "review_decisions_executed": False,
    }

    return model

