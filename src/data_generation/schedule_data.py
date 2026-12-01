
"""
SkillPath AI
Session 2B - Learning Capacity and Schedule Events
"""

import csv
from datetime import date, timedelta

from .common import (
    MASTER_DIR,
    DATASET_VERSION,
    AS_OF_DATE,
    PLANNING_WEEKS,
    write_csv,
    write_json,
)


PLANNING_START = date.fromisoformat(AS_OF_DATE)


# Synthetic business capacity assumptions.
# Shift information comes from employee master.

BASELINE_CAPACITY = {
    "EMP001": 8.0,
    "EMP002": 6.0,
    "EMP003": 6.0,
    "EMP004": 6.0,
}


# ============================================================
# 1. LOAD EMPLOYEE MASTER
# ============================================================

def load_employees():

    with (MASTER_DIR / "employees.csv").open(
        encoding="utf-8"
    ) as file:

        return list(csv.DictReader(file))


# ============================================================
# 2. GENERATE WEEKLY AVAILABILITY
# ============================================================

def build_availability():

    employees = load_employees()

    records = []

    for employee in employees:

        employee_id = employee["employee_id"]

        if employee_id not in BASELINE_CAPACITY:
            raise ValueError(
                f"No capacity assumption for {employee_id}"
            )

        for week in range(PLANNING_WEEKS):

            week_start = (
                PLANNING_START
                + timedelta(weeks=week)
            )

            week_end = (
                week_start
                + timedelta(days=6)
            )

            records.append({
                "employee_id": employee_id,
                "week_number": week + 1,
                "week_start": week_start.isoformat(),
                "week_end": week_end.isoformat(),
                "learning_hours": BASELINE_CAPACITY[
                    employee_id
                ],
                "shift_type": employee["shift_type"],
                "available_at": (
                    f"{AS_OF_DATE}T08:00:00+05:30"
                ),
                "record_version": DATASET_VERSION,
            })

    return records


# ============================================================
# 3. GENERATE DISRUPTION EVENTS
# ============================================================

def build_schedule_events():

    def event(
        event_id,
        employee_id,
        event_type,
        reason_category,
        first_week,
        last_week,
        new_hours,
        announced_days_after_start,
        announcement_time,
    ):

        effective_from = (
            PLANNING_START
            + timedelta(weeks=first_week - 1)
        )

        effective_to = (
            PLANNING_START
            + timedelta(
                weeks=last_week - 1,
                days=6
            )
        )

        announcement_date = (
            PLANNING_START
            + timedelta(days=announced_days_after_start)
        )

        return {
            "event_id": event_id,
            "employee_id": employee_id,
            "event_type": event_type,
            "reason_category": reason_category,
            "effective_from": effective_from.isoformat(),
            "effective_to": effective_to.isoformat(),
            "original_learning_hours": BASELINE_CAPACITY[
                employee_id
            ],
            "new_learning_hours": new_hours,
            "event_timestamp": (
                f"{announcement_date.isoformat()}"
                f"T{announcement_time}+05:30"
            ),
            "record_version": DATASET_VERSION,
        }

    return [

        event(
            "EVT001",
            "EMP001",
            "WORKLOAD_CHANGE",
            "OPERATIONAL_PEAK",
            2, 3,
            2.0,
            4,
            "10:00:00",
        ),

        event(
            "EVT002",
            "EMP002",
            "AVAILABILITY_CHANGE",
            "APPROVED_UNAVAILABILITY",
            3, 4,
            0.0,
            11,
            "10:00:00",
        ),

        event(
            "EVT003",
            "EMP003",
            "WORKLOAD_CHANGE",
            "RELEASE_CRUNCH",
            2, 3,
            1.5,
            4,
            "14:00:00",
        ),
    ]


# ============================================================
# 4. MAIN GENERATION FUNCTION
# ============================================================

def generate_schedule_data():

    print("\nGenerating learning capacity data")

    availability = build_availability()
    events = build_schedule_events()

    write_csv(
        availability,
        "schedules/availability.csv",
    )

    write_json(
        events,
        "schedules/schedule_events.json",
    )

    summary = {
        "availability_records": len(availability),
        "schedule_events": len(events),
    }

    print(f"Planning start: {PLANNING_START}")
    print(f"Planning weeks: {PLANNING_WEEKS}")

    for name, count in summary.items():
        print(f"{name}: {count}")

    return summary


if __name__ == "__main__":
    generate_schedule_data()