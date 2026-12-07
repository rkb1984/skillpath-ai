"""Summarize structured event-listener execution logs."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path
from statistics import mean, median


def summarize(paths):
    records = []

    for path in paths:
        for line in Path(path).read_text().splitlines():
            if line.strip():
                records.append(json.loads(line))

    statuses = Counter()
    errors = Counter()
    receipts = {}
    durations = []
    shortages = {}

    for record in records:
        status = record["status"]
        duration = record["duration_seconds"]

        if record["operation"] != "EVENT_REPLAN":
            raise ValueError("Unexpected operation")

        if status not in (
            "DRAFT_RECEIPT",
            "FAILED_OR_UNCONFIRMED",
        ):
            raise ValueError("Unknown status")

        if (
            type(duration) not in (int, float)
            or not math.isfinite(duration)
            or duration < 0
        ):
            raise ValueError("Invalid duration")

        statuses[status] += 1
        durations.append(duration * 1000)

        if status == "FAILED_OR_UNCONFIRMED":
            errors[record["error_type"]] += 1
            continue

        receipt = record["receipt"]

        if (
            receipt["status"] != "DRAFT"
            or receipt["approval_granted"] is not False
        ):
            raise ValueError("Invalid governance receipt")

        event_id = receipt["event_id"]

        if event_id in receipts:
            if receipts[event_id] != receipt:
                raise ValueError("Conflicting event receipt")

        receipts[event_id] = receipt
        shortages[event_id] = receipt["unallocated_minutes"]

    total = len(records)
    successful = statuses["DRAFT_RECEIPT"]
    failed = statuses["FAILED_OR_UNCONFIRMED"]

    return {
        "total_deliveries": total,
        "successful_receipts": successful,
        "failed_or_unconfirmed": failed,
        "success_rate_pct": (
            round(100 * successful / total, 2)
            if total else None
        ),
        "unique_confirmed_events": len(receipts),
        "repeated_receipts": successful - len(receipts),
        "unique_revisions": len({
            r["revision_id"] for r in receipts.values()
        }),
        "infeasible_plans": sum(
            r["full_feasibility"] == "INFEASIBLE"
            for r in receipts.values()
        ),
        "unknown_feasibility_plans": sum(
            r["full_feasibility"] == "UNKNOWN"
            for r in receipts.values()
        ),
        "unallocated_learning_hours": sum(
            shortages.values()
        ) / 60,
        "automatic_approvals": 0,
        "error_counts": dict(errors),
        "latency_ms": {
            "mean": round(mean(durations), 3)
            if durations else None,
            "median": round(median(durations), 3)
            if durations else None,
            "maximum": round(max(durations), 3)
            if durations else None,
        },
        "alerts": {
            "delivery_failure": failed > 0,
            "infeasible_plan": any(
                r["full_feasibility"] == "INFEASIBLE"
                for r in receipts.values()
            ),
            "unknown_feasibility": any(
                r["full_feasibility"] == "UNKNOWN"
                for r in receipts.values()
            ),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args()

    print(json.dumps(
        summarize(args.logs),
        indent=2,
        sort_keys=True,
    ))


if __name__ == "__main__":
    main()
