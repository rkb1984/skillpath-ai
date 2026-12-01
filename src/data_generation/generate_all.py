
"""
SkillPath AI
Unified Synthetic Data Generation Pipeline

Execution:
    python -m src.data_generation.generate_all
"""

from time import perf_counter

from .common import DATASET_VERSION, AS_OF_DATE

from .master_data import generate_master_data
from .evidence_data import generate_evidence_data
from .schedule_data import generate_schedule_data


def main():

    start = perf_counter()

    print("=" * 60)
    print("SKILLPATH AI - DATA GENERATION PIPELINE")
    print("=" * 60)

    print(f"Dataset version: {DATASET_VERSION}")
    print(f"Simulation date: {AS_OF_DATE}")

    stages = [
        ("MASTER_DATA", generate_master_data),
        ("EVIDENCE_DATA", generate_evidence_data),
        ("SCHEDULE_DATA", generate_schedule_data),
    ]

    results = {}

    for stage_name, stage_function in stages:

        print(f"\n[START] {stage_name}")

        stage_start = perf_counter()

        try:

            result = stage_function()

            elapsed = perf_counter() - stage_start

            results[stage_name] = {
                "status": "SUCCESS",
                "duration_seconds": round(elapsed, 4),
                "summary": result,
            }

            print(f"[SUCCESS] {stage_name}")

        except Exception as error:

            print(f"[FAILED] {stage_name}")
            print(f"Error: {error}")

            # Re-raise the exception so later stages do not run.
            raise

    print("\n" + "=" * 60)
    print("PIPELINE EXECUTION SUMMARY")
    print("=" * 60)

    for name, result in results.items():

        print(
            f"{name}: "
            f"{result['status']} "
            f"({result['duration_seconds']} seconds)"
        )

    total_elapsed = perf_counter() - start

    print(f"\nTotal duration: {total_elapsed:.4f} seconds")
    print("All generation stages completed successfully.")

    return results


if __name__ == "__main__":
    main()
