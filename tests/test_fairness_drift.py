"""Fairness parity, counterfactual checks and continual-learning triggers."""

import json
import os
import shutil
from pathlib import Path

import pytest

from src.orchestration import drift_triggers as dt
from src.planning import fairness

CONFIG = dt.load_config()


# Fairness ---------------------------------------------------------------------

def outcome(journey, shift, leave, coverage=1.0, adjusted=1.0, raw=1.0):
    return {
        "journey_id": journey, "employee_id": journey.replace("J", "EMP"),
        "shift_type": shift, "approved_leave": leave,
        "coverage_ratio": coverage, "capacity_adjusted_allocation": adjusted,
        "after_allocation_ratio": raw,
    }


def by_metric(report, attribute):
    return {p["metric"]: p for p in report if p.get("attribute") == attribute and "metric" in p}


def test_protected_fields_are_found_anywhere_in_the_input():
    data = {"rows": {"weekly_capacity": [{"learning_hours": 6}, {"shift_type": "ROTATIONAL"}]}}
    assert fairness.find_protected_fields(data) == ["input.rows.weekly_capacity[1].shift_type"]
    assert fairness.find_protected_fields({"rows": {"x": [1, 2]}}) == []


def test_leave_counterfactual_zeroes_weeks_and_keeps_totals_consistent():
    weeks = [{"week_number": n, "learning_hours": 6.0, "cumulative_hours": 6.0 * n} for n in (1, 2, 3, 4)]
    data = {"rows": {"weekly_capacity": weeks,
                     "capacity": [{"weekly_capacity": [dict(w) for w in weeks],
                                   "deadline_capacity_hours": 24.0}]}}
    changed = fairness.with_approved_leave(data)
    hours = [w["learning_hours"] for w in changed["rows"]["weekly_capacity"]]
    assert hours == [6.0, 6.0, 0.0, 0.0]
    assert changed["rows"]["weekly_capacity"][-1]["cumulative_hours"] == 12.0
    assert changed["rows"]["capacity"][0]["deadline_capacity_hours"] == 12.0
    # The original is untouched.
    assert data["rows"]["weekly_capacity"][2]["learning_hours"] == 6.0


def test_equal_decisions_are_in_band_and_capacity_gaps_go_to_the_manager():
    report = fairness.parity_report([
        outcome("J001", "DAY", False),
        outcome("J002", "DAY", True),
        outcome("J003", "ROTATIONAL", False, raw=0.45),
    ])
    shift = by_metric(report, "shift_type")
    assert shift["coverage_ratio"]["verdict"] == "ok"
    assert shift["capacity_adjusted_allocation"]["parity_ratio"] == 1.0
    assert shift["after_allocation_ratio"]["verdict"] == "capacity gap - manager action"
    summary = fairness.fairness_summary(
        [{"protected_fields_found": [], "checks": [{"passed": True}]}], report)
    assert summary["fair"] is True
    # J003's shortfall also drags down the no-leave cohort: (1.0 + 0.45) / 2.
    assert summary["outcome_gaps"] == [
        "shift_type: after_allocation_ratio ratio 0.45",
        "approved_leave: after_allocation_ratio ratio 0.725",
    ]


def test_unequal_decisions_in_a_small_cohort_are_sent_for_review():
    report = fairness.parity_report([
        outcome("J001", "DAY", False, coverage=1.0),
        outcome("J003", "ROTATIONAL", False, coverage=0.5),
    ])
    coverage = by_metric(report, "shift_type")["coverage_ratio"]
    assert coverage["within_band"] is False
    assert coverage["verdict"] == "review - small cohort"
    summary = fairness.fairness_summary(
        [{"protected_fields_found": [], "checks": [{"passed": True}]}], report)
    assert summary["fair"] is False


def test_single_cohort_is_skipped_not_scored():
    report = fairness.parity_report([outcome("J001", "DAY", False), outcome("J002", "DAY", False)])
    assert {"attribute": "shift_type", "skipped": "only one cohort present"} in report


# Drift triggers ----------------------------------------------------------------

SKILLS = [{"skill_id": "SK001", "skill_name": "Python"},
          {"skill_id": "SK010", "skill_name": "LangGraph Workflows"}]


def jd(role, version, effective, levels, status="APPROVED"):
    return {"role_id": role, "jd_version": version, "status": status, "effective_from": effective,
            "requirements": [{"skill_id": s, "skill_name": s, "target_level": l} for s, l in levels.items()]}


def journey(jid, role, version, kind):
    return {"journey_id": jid, "employee_id": "EMP" + jid[1:], "target_role_id": role,
            "target_jd_version": version, "journey_type": kind}


def test_no_jd_trigger_while_plans_use_the_latest_jd():
    jds = [jd("ROLE_PM", "1.0", "2026-11-01", {"SK001": 3})]
    assert dt.jd_triggers([journey("J002", "ROLE_PM", "1.0", "PROMOTION")], jds, SKILLS,
                          "2026-12-13", CONFIG) == []


def test_newer_jd_raises_evolution_promotion_bar_and_new_skill_triggers():
    jds = [
        jd("ROLE_PM", "1.0", "2026-11-01", {"SK001": 3}),
        jd("ROLE_PM", "1.1", "2026-12-10", {"SK001": 4, "SK099": 2}),
        jd("ROLE_PM", "2.0", "2027-02-01", {"SK001": 5}),                # not effective yet
        jd("ROLE_PM", "1.2", "2026-12-01", {"SK001": 5}, status="DRAFT"),  # not approved
    ]
    found = dt.jd_triggers([journey("J002", "ROLE_PM", "1.0", "PROMOTION")], jds, SKILLS,
                           "2026-12-13", CONFIG)
    kinds = {t["type"]: t for t in found}
    assert set(kinds) == {"JD_EVOLVED", "PROMOTION_BAR_CHANGED", "NEW_TECH_STACK"}
    assert kinds["JD_EVOLVED"]["subject"] == "ROLE_PM 1.0 -> 1.1"
    assert "SK001 3->4" in kinds["PROMOTION_BAR_CHANGED"]["detail"]
    assert kinds["NEW_TECH_STACK"]["affected_journeys"] == ["J002"]


def test_bar_changes_only_matter_for_promotion_journeys():
    jds = [jd("ROLE_AI", "1.0", "2026-11-01", {"SK001": 3}),
           jd("ROLE_AI", "1.1", "2026-12-10", {"SK001": 4})]
    found = dt.jd_triggers([journey("J003", "ROLE_AI", "1.0", "POC")], jds, SKILLS, "2026-12-13", CONFIG)
    assert [t["type"] for t in found] == ["JD_EVOLVED"]


def test_unknown_tools_in_poc_briefs_trigger_but_known_ones_do_not():
    documents = [
        {"source_id": "D1", "employee_id": "EMP003", "source_type": "POC_BRIEF",
         "text": "Build it with LangGraph and Python, deploy on Kubernetes, stream via Kafka."},
        # Résumés are not scanned: only briefs, KT and Week-1 notes describe new work.
        {"source_id": "D2", "employee_id": "EMP001", "source_type": "RESUME", "text": "Terraform"},
    ]
    found = dt.new_tech_triggers(documents, SKILLS, [], {"EMP003": ["J003"]}, CONFIG)
    assert sorted(t["subject"] for t in found) == ["kafka", "kubernetes"]
    assert all(t["affected_journeys"] == ["J003"] for t in found)


def impact(jid, employee, delay, short=0.0, events=("E1",)):
    return {"journey_id": jid, "employee_id": employee, "event_ids": list(events),
            "after_unallocated_hours": short,
            "completion_anchor_change": {"delta_days": delay}}


def test_portfolio_slippage_alert_and_recurring_events():
    summary, found = dt.slippage_triggers([
        impact("J001", "EMP001", 21),
        impact("J002", "EMP002", 3, events=("E2", "E3")),
        impact("J003", "EMP003", None, short=25.0),
    ], CONFIG)
    assert summary["slipped_journeys"] == ["J001", "J003"]
    kinds = {t["type"]: t for t in found}
    assert kinds["SCHEDULE_SLIPPAGE"]["severity"] == "alert"
    assert kinds["RECURRING_SLIPPAGE"]["subject"] == "EMP002"


def test_quiet_schedule_raises_nothing():
    summary, found = dt.slippage_triggers([impact("J001", "EMP001", 0)], CONFIG)
    assert found == [] and summary["slip_rate"] == 0.0


def test_stale_evidence_trigger():
    rows = [{"freshness": 0.9}, {"freshness": 0.2}, {"freshness": 0.3}, {"freshness": None}]
    summary, found = dt.freshness_triggers(rows, CONFIG)
    assert summary == {"observed": 3, "stale": 2, "stale_share": 0.667}
    assert [t["type"] for t in found] == ["STALE_EVIDENCE"]


# Against a real pipeline run ---------------------------------------------------

@pytest.fixture(scope="module")
def context():
    run_directory = os.environ.get("DEMO_RUN")
    if not run_directory:
        pytest.skip("DEMO_RUN is not set")
    from dashboard.services.runtime_context import load_runtime_context
    return load_runtime_context(Path(run_directory))


def test_shift_and_leave_never_change_a_recommendation(context):
    from dashboard.services.fairness_drift_service import build_fairness

    report = build_fairness(context)
    summary = report["summary"]
    assert summary["counterfactual_checks"] == 6          # 3 journeys x 2 scenarios
    assert summary["counterfactual_passed"] == 6
    assert summary["protected_fields_in_planning_input"] == []
    assert summary["fair"] is True

    shift = by_metric(report["parity"], "shift_type")
    assert shift["coverage_ratio"]["parity_ratio"] == 1.0
    assert shift["capacity_adjusted_allocation"]["parity_ratio"] == 1.0
    # J003 (rotational) is short of hours after the release crunch: a
    # workload signal, not a lower-quality plan.
    assert shift["after_allocation_ratio"]["verdict"] == "capacity gap - manager action"

    leave = by_metric(report["parity"], "approved_leave")
    assert leave["coverage_ratio"]["parity_ratio"] == 1.0


def test_baseline_run_only_flags_schedule_slippage(context):
    from dashboard.services.fairness_drift_service import build_drift

    report = build_drift(context, as_of="2026-12-13")
    assert [t["type"] for t in report["triggers"]] == ["SCHEDULE_SLIPPAGE"]
    assert report["slippage"]["slipped_journeys"] == ["J001", "J002", "J003"]


def test_what_if_scenario_raises_jd_bar_and_stack_triggers(context):
    from dashboard.services.fairness_drift_service import build_drift

    report = build_drift(context, scenario=True, as_of="2026-12-13")
    kinds = {}
    for t in report["triggers"]:
        kinds.setdefault(t["type"], []).append(t)

    assert sorted(t["subject"] for t in kinds["JD_EVOLVED"]) == [
        "ROLE_AI_POC 1.0 -> 1.1", "ROLE_PM 1.0 -> 1.1"]
    assert kinds["PROMOTION_BAR_CHANGED"][0]["affected_journeys"] == ["J002"]
    stacks = {t["subject"] for t in kinds["NEW_TECH_STACK"]}
    assert {"Kubernetes Deployment", "kafka", "kubernetes", "terraform"} <= stacks


def test_feature_release_drift_uses_the_record_comparator(context, tmp_path):
    from dashboard.services.fairness_drift_service import build_drift

    copy = tmp_path / "release"
    shutil.copytree(context.feature_directory, copy)
    same = build_drift(context, baseline_release=copy, as_of="2026-12-13")
    assert same["release_comparison"]["affected_records"] == 0
    assert "FEATURE_RELEASE_DRIFT" not in {t["type"] for t in same["triggers"]}

    actions = json.loads((copy / "actions.json").read_text(encoding="utf-8"))
    actions[0]["planning_days"] += 7
    (copy / "actions.json").write_text(json.dumps(actions), encoding="utf-8")
    changed = build_drift(context, baseline_release=copy, as_of="2026-12-13")
    assert changed["release_comparison"]["affected_records"] == 1
    drift = next(t for t in changed["triggers"] if t["type"] == "FEATURE_RELEASE_DRIFT")
    assert drift["subject"] == "actions"
