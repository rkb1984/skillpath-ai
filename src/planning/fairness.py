"""Fairness checks for shift patterns and approved leave.

The brief asks that people on rotational shifts or approved leave are not
penalised. Three checks back that up.

1. Protected fields stay out. Shift type and leave reasons must never appear
   in the planning input the recommender reads. Capacity is the only
   schedule signal that gets in, and the recommender ignores it.

2. Counterfactuals. Take a real planning input, change the person's weekly
   hours (two weeks of approved leave, or a heavy rotation at 1.5 h/week) and
   run the recommender again. The decision (modules, order, hours, coverage)
   must come out byte-for-byte the same. Only the schedule may move.

3. Cohort parity. Compare outcomes for DAY vs ROTATIONAL shifts and for
   people with vs without approved leave, using the four-fifths band
   [0.8, 1.25] on the ratio of cohort means:
   - gap coverage of the recommended plan (decision quality)
   - capacity-adjusted allocation: allocated / min(required, eligible
     hours). This asks whether the scheduler used the hours the person
     actually had.
   - raw allocation after schedule events. This is shown for transparency,
     but a gap here means fewer hours were available. That is a workload
     signal for the manager, not a judgement about the employee.

With four synthetic employees every cohort is tiny, so an out-of-band ratio
is flagged for human review rather than called bias.
"""
from copy import deepcopy
from statistics import mean

from src.features.publication import canonical
from src.planning.contracts import PlanningInput
from src.planning.recommender import recommend

PROTECTED_FIELDS = frozenset({"shift_type", "reason_category", "leave_type"})
BAND = (0.8, 1.25)
# Below this many people a ratio prompts a review; it is not evidence.
MIN_COHORT = 10

METRICS = {
    "coverage_ratio": (
        "decision",
        "Share of development gaps the recommended plan covers",
    ),
    "capacity_adjusted_allocation": (
        "scheduling",
        "Allocated hours / min(required, eligible hours) after events",
    ),
    "after_allocation_ratio": (
        "outcome",
        "Allocated / required hours after events (depends on hours available)",
    ),
}


def find_protected_fields(value, path="input"):
    """Return every place a protected field shows up in a nested structure."""
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}"
            if key in PROTECTED_FIELDS:
                found.append(where)
            found.extend(find_protected_fields(item, where))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(find_protected_fields(item, f"{path}[{index}]"))
    return found


def decide(input_dict):
    """Run the recommender and keep only the capacity-independent decision."""
    recommendation = recommend(PlanningInput(canonical(input_dict))).as_dict()
    decision = recommendation["decision"]
    return {
        "decision_sha256": recommendation["decision_sha256"],
        "modules": [m["module_id"] for m in decision["selected_modules"]],
        "learning_hours": decision["learning_hours"],
        "coverage_ratio": decision["coverage_ratio"],
    }


def _reshape_capacity(input_dict, hours_for_week):
    changed = deepcopy(input_dict)
    rows = changed.get("rows") or {}

    def rewrite(weeks):
        running = 0.0
        for week in weeks:
            week["learning_hours"] = hours_for_week(week)
            running += week["learning_hours"]
            week["cumulative_hours"] = running
        return running

    rewrite(rows.get("weekly_capacity", []))
    for capacity in rows.get("capacity", []):
        total = rewrite(capacity.get("weekly_capacity", []))
        for key in ("deadline_capacity_hours", "full_bucket_capacity_hours"):
            if key in capacity:
                capacity[key] = total
    return changed


def with_approved_leave(input_dict, weeks=(3, 4)):
    return _reshape_capacity(
        input_dict,
        lambda week: 0.0 if week["week_number"] in weeks else week["learning_hours"],
    )


def with_heavy_rotation(input_dict, hours=1.5):
    return _reshape_capacity(
        input_dict, lambda week: min(hours, week["learning_hours"])
    )


SCENARIOS = {
    "approved leave (weeks 3-4 at 0 h)": with_approved_leave,
    "rotational shift (1.5 h every week)": with_heavy_rotation,
}


def counterfactual_check(journey_id, input_dict):
    leaks = find_protected_fields(input_dict)
    base = decide(input_dict)
    results = []
    for name, change in SCENARIOS.items():
        alternative = decide(change(input_dict))
        results.append({
            "journey_id": journey_id,
            "scenario": name,
            "baseline_decision": base["decision_sha256"][:16],
            "counterfactual_decision": alternative["decision_sha256"][:16],
            "same_modules_and_order": alternative["modules"] == base["modules"],
            "same_hours": alternative["learning_hours"] == base["learning_hours"],
            "same_coverage": alternative["coverage_ratio"] == base["coverage_ratio"],
            "passed": alternative == base and not leaks,
        })
    return {"journey_id": journey_id, "protected_fields_found": leaks,
            "checks": results}


def journey_outcome(journey_id, employee_id, shift_type, approved_leave,
                    coverage_ratio, impact):
    """One row per journey, built from the stored plan and its replan."""
    required = impact["required_hours"]
    eligible = impact["eligible_capacity_hours"]
    allocated = impact["after_allocated_hours"]
    reachable = min(required, eligible)
    return {
        "journey_id": journey_id,
        "employee_id": employee_id,
        "shift_type": shift_type,
        "approved_leave": approved_leave,
        "coverage_ratio": coverage_ratio,
        "required_hours": required,
        "eligible_capacity_hours": eligible,
        "after_allocated_hours": allocated,
        "after_allocation_ratio": impact["after_allocation_ratio"],
        "capacity_adjusted_allocation": (
            round(allocated / reachable, 4) if reachable else None
        ),
        "completion_delay_days": (impact.get("completion_anchor_change") or {}).get("delta_days"),
    }


def _verdict(kind, in_band, smallest):
    if in_band:
        return "ok"
    if kind == "outcome":
        return "capacity gap - manager action"
    if smallest < MIN_COHORT:
        return "review - small cohort"
    return "alert - investigate"


def parity_report(outcomes, attributes=("shift_type", "approved_leave")):
    results = []
    for attribute in attributes:
        groups = {}
        for row in outcomes:
            groups.setdefault(str(row[attribute]), []).append(row)
        if len(groups) < 2:
            results.append({"attribute": attribute, "skipped": "only one cohort present"})
            continue
        smallest = min(len(rows) for rows in groups.values())
        for metric, (kind, meaning) in METRICS.items():
            means = {}
            for value, rows in sorted(groups.items()):
                values = [r[metric] for r in rows if r[metric] is not None]
                means[value] = round(mean(values), 4) if values else None
            known = [m for m in means.values() if m is not None]
            if len(known) < 2:
                continue
            ratio = round(min(known) / max(known), 4) if max(known) > 0 else 1.0
            in_band = BAND[0] <= ratio <= BAND[1]
            results.append({
                "attribute": attribute,
                "metric": metric,
                "kind": kind,
                "meaning": meaning,
                "cohort_means": means,
                "cohort_sizes": {value: len(rows) for value, rows in sorted(groups.items())},
                "parity_ratio": ratio,
                "within_band": in_band,
                "verdict": _verdict(kind, in_band, smallest),
            })
    return results


def fairness_summary(counterfactuals, parity):
    checks = [c for item in counterfactuals for c in item["checks"]]
    leaks = [f for item in counterfactuals for f in item["protected_fields_found"]]
    gated = [p for p in parity if p.get("kind") in ("decision", "scheduling")]
    return {
        "counterfactual_checks": len(checks),
        "counterfactual_passed": sum(c["passed"] for c in checks),
        "protected_fields_in_planning_input": leaks,
        "decision_and_scheduling_metrics_in_band": all(p["within_band"] for p in gated),
        "outcome_gaps": [
            f"{p['attribute']}: {p['metric']} ratio {p['parity_ratio']}"
            for p in parity if p.get("kind") == "outcome" and not p["within_band"]
        ],
        "fair": bool(checks) and all(c["passed"] for c in checks) and not leaks
        and all(p["within_band"] for p in gated),
        "band": list(BAND),
        "min_cohort_for_conclusions": MIN_COHORT,
    }
