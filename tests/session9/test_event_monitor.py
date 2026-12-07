"""Operational monitoring regression tests."""

import json
import pytest

from src.orchestration.event_monitor import summarize


def success(event="EVT001", revision="PLAN001",
            minutes=1500, feasibility="INFEASIBLE"):
    return {
        "operation": "EVENT_REPLAN",
        "status": "DRAFT_RECEIPT",
        "duration_seconds": 0.02,
        "receipt": {
            "event_id": event,
            "revision_id": revision,
            "status": "DRAFT",
            "approval_granted": False,
            "full_feasibility": feasibility,
            "unallocated_minutes": minutes,
        },
    }


def failure():
    return {
        "operation": "EVENT_REPLAN",
        "status": "FAILED_OR_UNCONFIRMED",
        "duration_seconds": 0.01,
        "error_type": "JSONDecodeError",
    }


def report(tmp_path, records):
    path = tmp_path / "events.jsonl"
    path.write_text(
        "".join(json.dumps(r) + "\n" for r in records)
    )
    return summarize([path])


def test_success_metrics(tmp_path):
    result = report(tmp_path, [success()])

    assert result["success_rate_pct"] == 100
    assert result["unique_confirmed_events"] == 1
    assert result["unallocated_learning_hours"] == 25
    assert result["infeasible_plans"] == 1
    assert result["alerts"]["infeasible_plan"] is True
    assert result["latency_ms"]["median"] == 20


def test_duplicate_receipt_not_double_counted(tmp_path):
    result = report(tmp_path, [success(), success()])

    assert result["total_deliveries"] == 2
    assert result["repeated_receipts"] == 1
    assert result["unique_revisions"] == 1
    assert result["unallocated_learning_hours"] == 25


def test_failure_monitoring(tmp_path):
    result = report(tmp_path, [failure(), success()])

    assert result["failed_or_unconfirmed"] == 1
    assert result["success_rate_pct"] == 50
    assert result["error_counts"] == {"JSONDecodeError": 1}
    assert result["alerts"]["delivery_failure"] is True


def test_unknown_feasibility(tmp_path):
    result = report(tmp_path, [
        success(minutes=0, feasibility="UNKNOWN")
    ])

    assert result["unknown_feasibility_plans"] == 1
    assert result["alerts"]["unknown_feasibility"] is True
    assert result["infeasible_plans"] == 0


def test_empty_log(tmp_path):
    result = report(tmp_path, [])

    assert result["total_deliveries"] == 0
    assert result["success_rate_pct"] is None
    assert result["latency_ms"]["median"] is None


def test_conflicting_receipts(tmp_path):
    with pytest.raises(ValueError, match="Conflicting"):
        report(tmp_path, [
            success(),
            success(revision="PLAN002"),
        ])


def test_unauthorized_approval_receipt(tmp_path):
    record = success()
    record["receipt"]["approval_granted"] = True

    with pytest.raises(ValueError, match="governance"):
        report(tmp_path, [record])


@pytest.mark.parametrize(
    "duration", [-1, True, float("inf"), float("nan")]
)
def test_invalid_latency(tmp_path, duration):
    record = success()
    record["duration_seconds"] = duration

    with pytest.raises(ValueError, match="duration"):
        report(tmp_path, [record])
