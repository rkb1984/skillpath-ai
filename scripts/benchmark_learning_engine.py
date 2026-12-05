"""Local latency benchmark for the SkillPath AI learning engine.

Sequential prototype measurements only.

Preparation and output verification are excluded from
timed intervals unless explicitly included in the operation.

Mutable operations use isolated database copies.
No authoritative data or accepted evidence is modified.
"""

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import csv
import gc
import hashlib
import json
import math
import os
import platform
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time

from src.features.publication import canonical, digest

from src.planning.inputs import load_planning_input
from src.planning.recommender import recommend
from src.planning.evaluation import build_evaluation

from src.planning.scheduler import (
    ScheduleDraft,
    schedule_batch,
)

from src.planning.schedule_validation import validate_batch

from src.planning.events import (
    validate_event,
    validate_visibility,
)

from src.planning.capacity_overlay import (
    CapacityOverlay,
    build_capacity_overlay,
)

from src.planning.work_evidence import (
    WorkReconciliation,
    validate_work_evidence,
    reconcile_work,
)

from src.planning.replanner import build_replan

from src.planning.replan_validation import validate_replan

from src.planning.timeline_diff import build_timeline_diff

from src.planning.repository import PlanRepository

from src.planning.operational_projection import (
    project_revision,
)

from src.planning.journey_projection import (
    project_journey_snapshot,
)


ROOT = Path(os.environ["EVIDENCE_DIR"]).resolve()

INTEGRATION = ROOT / "integration"

BASELINE = (
    Path.home()
    / "skillpath-evidence/session8/8.6-persistence"
)

RELEASE = os.environ["FEATURE_RELEASE_ID"]

JOURNEYS = (
    "J001", "J002", "J003", "J004", "J999"
)

ELIGIBLE = ("J001", "J002", "J003")

WARMUP = 3
SAMPLES = 30

WRITE_WARMUP = 2
WRITE_SAMPLES = 10

RAW = []
SUMMARIES = []


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def nearest_rank(values, percentile):

    ordered = sorted(values)

    assert ordered

    assert 0 < percentile <= 1

    index = math.ceil(
        percentile * len(ordered)
    ) - 1

    return ordered[index]


def verify_content(result, expected):

    assert result.content == expected, (
        "Benchmark output differs from accepted artifact"
    )


def verify_batch(results, expected):

    assert [r.content for r in results] == expected


def measure(
    operation_id,
    operation,
    workload,
    function,
    verify,
    *,
    samples=SAMPLES,
    warmup=WARMUP,
    prepare=None,
    cleanup=None,
):

    timings = []

    for iteration in range(warmup + samples):

        # Setup is deliberately outside the measured interval.
        state = prepare() if prepare else None

        try:

            start = time.perf_counter_ns()

            result = function(state)

            elapsed = time.perf_counter_ns() - start

            assert elapsed >= 0

            # Correctness verification is outside timing.
            verify(result, state)

            if iteration >= warmup:

                sample_number = iteration - warmup + 1

                timings.append(elapsed)

                RAW.append({
                    "operation_id": operation_id,
                    "operation": operation,
                    "workload": workload,
                    "sample": sample_number,
                    "elapsed_ns": elapsed,
                })

        finally:

            if cleanup:
                cleanup(state)

    assert len(timings) == samples

    mean_ns = statistics.mean(timings)

    sd_ns = (
        statistics.stdev(timings)
        if len(timings) > 1 else 0.0
    )

    row = {
        "operation_id": operation_id,
        "operation": operation,
        "workload": workload,
        "samples": samples,
        "warmup": warmup,
        "min_ms": min(timings) / 1e6,
        "mean_ms": mean_ns / 1e6,
        "p50_ms": statistics.median(timings) / 1e6,
        "p95_ms": nearest_rank(timings, 0.95) / 1e6,
        "max_ms": max(timings) / 1e6,
        "stdev_ms": sd_ns / 1e6,
        "cv_percent": (
            sd_ns / mean_ns * 100
            if mean_ns else 0.0
        ),
    }

    SUMMARIES.append(row)

    print(
        f"{operation_id:<5} "
        f"{operation:<32} "
        f"{workload:<20} "
        f"n={samples:<3} "
        f"p50={row['p50_ms']:>10.3f} ms "
        f"p95={row['p95_ms']:>10.3f} ms",
        flush=True,
    )


def baseline_artifact(folder, journey):

    return (
        BASELINE / folder / f"{journey}.json"
    ).read_bytes()


def operational_artifact(folder, journey):

    return (
        INTEGRATION / folder / f"{journey}.json"
    ).read_bytes()


def operational_context(journey):

    draft = ScheduleDraft(
        baseline_artifact(
            "canonical-schedules",
            journey,
        )
    )

    overlay = CapacityOverlay(
        operational_artifact(
            "canonical-capacity-overlays",
            journey,
        )
    )

    work = WorkReconciliation(
        operational_artifact(
            "canonical-work-reconciliations",
            journey,
        )
    )

    events = []

    for context in overlay.as_dict()["events"]:

        event = validate_event(context["event"])

        assert event.fingerprint == (
            context["event_sha256"]
        )

        events.append(
            validate_visibility(
                event,
                decision_cutoff=context[
                    "decision_cutoff"
                ],
                received_at=context["received_at"],
                as_of=context["as_of"],
            )
        )

    work_data = work.as_dict()

    evidence = [
        validate_work_evidence(row["evidence"])
        for row in work_data["evidence"]
    ]

    return (
        draft,
        overlay,
        work,
        events,
        evidence,
        work_data["as_of"],
    )


def inventory(repo):

    with closing(
        sqlite3.connect(
            repo.path.resolve().as_uri() + "?mode=ro",
            uri=True,
        )
    ) as db:

        return {
            name: db.execute(
                "SELECT COUNT(*) FROM " + name
            ).fetchone()[0]

            for name in (
                "plan_revisions",
                "plan_state",
                "review_history",
                "requests",
            )
        }


def baseline_pipeline(backend):

    items = []

    for journey in JOURNEYS:

        p = load_planning_input(
            RELEASE,
            journey,
            backend=backend,
        )

        r = recommend(p)

        e = build_evaluation(p, r)

        items.append((p, r, e))

    drafts = schedule_batch(items)

    validate_batch(items, drafts)

    return items, drafts


def main():

    assert ROOT != Path(
        os.environ["PREVIOUS_EVIDENCE_DIR"]
    ).resolve()

    assert INTEGRATION.is_dir()

    output = ROOT / "benchmarks"

    output.mkdir(exist_ok=False)

    print("SkillPath AI learning-engine benchmark")

    print("UTC start:", datetime.now(timezone.utc).isoformat())

    print("Python:", sys.version)

    print("Standard samples:", SAMPLES)

    print("Transactional samples:", WRITE_SAMPLES)

    print("=" * 100)

    # -------------------------------------------------
    # B01-B04: Retrieval, recommendation and evaluation
    # -------------------------------------------------

    prepared_items = []

    for journey in JOURNEYS:

        expected_input = baseline_artifact(
            "canonical-planning-inputs",
            journey,
        )

        expected_rec = baseline_artifact(
            "canonical-recommendations",
            journey,
        )

        expected_eval = baseline_artifact(
            "canonical-evaluations",
            journey,
        )

        p = load_planning_input(
            RELEASE,
            journey,
            backend="online",
        )

        r = recommend(p)

        e = build_evaluation(p, r)

        verify_content(p, expected_input)

        verify_content(r, expected_rec)

        verify_content(e, expected_eval)

        prepared_items.append((p, r, e))

        for op_id, backend in (
            ("B01", "online"),
            ("B02", "offline"),
        ):

            measure(
                op_id,
                f"{backend}_planning_input",
                journey,
                lambda _, j=journey, b=backend:
                    load_planning_input(
                        RELEASE,
                        j,
                        backend=b,
                    ),
                lambda result, _, expected=expected_input:
                    verify_content(result, expected),
            )

        measure(
            "B03",
            "recommendation",
            journey,
            lambda _, p=p: recommend(p),
            lambda result, _, expected=expected_rec:
                verify_content(result, expected),
        )

        measure(
            "B04",
            "evaluation",
            journey,
            lambda _, p=p, r=r:
                build_evaluation(p, r),
            lambda result, _, expected=expected_eval:
                verify_content(result, expected),
        )

    # -------------------------------------------------
    # B05-B06: Baseline batch scheduling and validation
    # -------------------------------------------------

    expected_drafts = [
        baseline_artifact(
            "canonical-schedules",
            journey,
        )
        for journey in JOURNEYS
    ]

    drafts = schedule_batch(prepared_items)

    verify_batch(drafts, expected_drafts)

    validation_result = validate_batch(
        prepared_items,
        drafts,
    )

    measure(
        "B05",
        "baseline_schedule_batch",
        "five_journeys",
        lambda _: schedule_batch(prepared_items),
        lambda result, _:
            verify_batch(result, expected_drafts),
    )

    measure(
        "B06",
        "baseline_batch_validation",
        "five_journeys",
        lambda _: validate_batch(
            prepared_items,
            drafts,
        ),
        lambda result, _:
            verify_baseline_validation(
                result,
                validation_result,
            ),
    )

    # -------------------------------------------------
    # B07-B11 and B16: Operational calculations
    # -------------------------------------------------

    for journey in ELIGIBLE:

        (
            draft,
            overlay,
            work,
            events,
            evidence,
            as_of,
        ) = operational_context(journey)

        expected_replan = operational_artifact(
            "canonical-replans",
            journey,
        )

        expected_validation = operational_artifact(
            "canonical-replan-validations",
            journey,
        )

        expected_diff = operational_artifact(
            "canonical-timeline-diffs",
            journey,
        )

        candidate = build_replan(
            draft,
            overlay,
            work,
        )

        verify_content(candidate, expected_replan)

        measure(
            "B07",
            "capacity_overlay",
            journey,
            lambda _: build_capacity_overlay(
                draft,
                events,
            ),
            lambda result, _:
                verify_content(
                    result,
                    overlay.content,
                ),
        )

        measure(
            "B08",
            "work_reconciliation",
            journey,
            lambda _: reconcile_work(
                draft,
                evidence,
                as_of=as_of,
            ),
            lambda result, _:
                verify_content(
                    result,
                    work.content,
                ),
        )

        measure(
            "B09",
            "remaining_work_replan",
            journey,
            lambda _: build_replan(
                draft,
                overlay,
                work,
            ),
            lambda result, _:
                verify_content(
                    result,
                    expected_replan,
                ),
        )

        measure(
            "B10",
            "independent_replan_validation",
            journey,
            lambda _: validate_replan(
                draft,
                overlay,
                work,
                candidate,
            ),
            lambda result, _:
                verify_content(
                    result,
                    expected_validation,
                ),
        )

        measure(
            "B11",
            "timeline_diff",
            journey,
            lambda _: build_timeline_diff(
                draft,
                overlay,
                work,
                candidate,
            ),
            lambda result, _:
                verify_content(
                    result,
                    expected_diff,
                ),
        )

        def integrated_calculation(_):

            o = build_capacity_overlay(
                draft, events
            )

            w = reconcile_work(
                draft,
                evidence,
                as_of=as_of,
            )

            c = build_replan(draft, o, w)

            v = validate_replan(draft, o, w, c)

            d = build_timeline_diff(draft, o, w, c)

            return o, w, c, v, d

        def verify_integrated(results, _):

            expected = (
                overlay.content,
                work.content,
                expected_replan,
                expected_validation,
                expected_diff,
            )

            assert tuple(
                value.content for value in results
            ) == expected

        measure(
            "B16",
            "integrated_operational_calculation",
            journey,
            integrated_calculation,
            verify_integrated,
        )

    # -------------------------------------------------
    # B12-B13: Initial persistence versus replay
    # -------------------------------------------------

    benchmark_transactions(output)

    # -------------------------------------------------
    # B14-B15: Operational read projections
    # -------------------------------------------------

    benchmark_projections()

    # -------------------------------------------------
    # B17: Complete baseline pipeline, by backend
    # -------------------------------------------------

    for backend in ("online", "offline"):

        def verify_pipeline(result, _):

            items, generated = result

            verify_batch(
                generated,
                expected_drafts,
            )

            for journey, item in zip(
                JOURNEYS, items
            ):

                for folder, artifact in zip(
                    (
                        "canonical-planning-inputs",
                        "canonical-recommendations",
                        "canonical-evaluations",
                    ),
                    item,
                ):

                    verify_content(
                        artifact,
                        baseline_artifact(
                            folder,
                            journey,
                        ),
                    )

        measure(
            "B17",
            "integrated_baseline_pipeline",
            backend,
            lambda _, b=backend:
                baseline_pipeline(b),
            verify_pipeline,
        )

    # -------------------------------------------------
    # Persist raw and summarized measurements
    # -------------------------------------------------

    write_results(output)

    print("=" * 100)

    print("Benchmark workloads:", len(SUMMARIES))

    print("Measured observations:", len(RAW))

    print("ALL BENCHMARK OUTPUT CONTRACTS: PASS")

    print("LEARNING ENGINE PERFORMANCE BENCHMARK: PASS")


def verify_baseline_validation(actual, expected):

    # The accepted baseline validator may return None
    # or a structured validation result. Preserve its
    # actual return contract.

    if hasattr(expected, "content"):

        assert actual.content == expected.content

    else:

        assert actual == expected


def benchmark_transactions(output):

    # Reuse the accepted demonstration's exact
    # operational artifact preparation interface.
    #
    # Import only after redirecting the helper's
    # EVIDENCE_DIR to the copied integration context.

    original_environment = os.environ["EVIDENCE_DIR"]

    os.environ["EVIDENCE_DIR"] = str(INTEGRATION)

    try:

        from scripts.demo_event_repository import (
            artifacts,
            PARENTS,
            REPLAN_REFERENCES,
        )

    finally:

        os.environ["EVIDENCE_DIR"] = original_environment

    source = (
        Path(os.environ["PREVIOUS_EVIDENCE_DIR"])
        / "database-backups/pre-8.7.7.sqlite3"
    )

    original_hash = file_hash(source)

    assert original_hash == (
        "280b7145557e21c206e29245186e58f61"
        "eebc804d7073309b273ef3cc8b2c8f5"
    )

    # J001 and J002 have approved original parents.
    # J003 requires separate human draft resolution,
    # so it is excluded from this initial-write benchmark.

    for journey in ("J001", "J002"):

        args = artifacts(journey)

        parent = PARENTS[journey]

        def consume(repo):

            return repo.consume_event(
                *args,
                expected_parent=parent,
                actor="event-planner",
                role="PLANNER",
                reason="Validated operational schedule event",
            )

        def prepare():

            temporary = tempfile.TemporaryDirectory(
                prefix="skillpath-benchmark-",
                dir=output,
            )

            directory = Path(temporary.name)

            shutil.copy2(
                source,
                directory / "operational-plans.sqlite3",
            )

            repo = PlanRepository(directory)

            before = inventory(repo)

            assert before == {
                "plan_revisions": 5,
                "plan_state": 5,
                "review_history": 14,
                "requests": 11,
            }

            return temporary, repo, before

        def cleanup(state):

            if state is not None:

                temporary, _, _ = state

                temporary.cleanup()

        def verify_write(result, state):

            _, repo, before = state

            assert result["status"] == "DRAFT"

            assert result["parent_id"] == parent

            assert result["replan_sha256"] == (
                REPLAN_REFERENCES[journey]
            )

            assert inventory(repo) == {
                key: value + 1
                for key, value in before.items()
            }

            assert repo.get(
                result["revision_id"]
            )["status"] == "DRAFT"

        measure(
            "B12",
            "initial_event_persistence",
            journey,
            lambda state: consume(state[1]),
            verify_write,
            samples=WRITE_SAMPLES,
            warmup=WRITE_WARMUP,
            prepare=prepare,
            cleanup=cleanup,
        )

        state = prepare()

        try:

            _, repo, _ = state

            committed = consume(repo)

            after = inventory(repo)

            def verify_replay(result, _):

                assert result == committed

                assert inventory(repo) == after

            measure(
                "B13",
                "idempotent_event_replay",
                journey,
                lambda _: consume(repo),
                verify_replay,
            )

        finally:

            cleanup(state)

    assert file_hash(source) == original_hash


def benchmark_projections():

    directory = INTEGRATION / "operational-governance"

    repo = PlanRepository(directory)

    before_hash = file_hash(repo.path)

    for journey in ELIGIBLE:

        expected_journey = (
            INTEGRATION
            / "canonical-journey-projections"
            / f"{journey}.json"
        ).read_bytes()

        data = json.loads(expected_journey)

        revision = data[
            "latest_revision"
        ]["revision_id"]

        event_ids = data["consumed_event_ids"]

        with closing(
            sqlite3.connect(
                repo.path.resolve().as_uri() + "?mode=ro",
                uri=True,
            )
        ) as db:

            ids = [
                row[0]

                for row in db.execute("""
                    SELECT revision_id
                    FROM plan_revisions
                    WHERE journey_id=?
                    ORDER BY version
                """, (journey,))
            ]

        expected_revision = canonical(
            data["latest_revision"]
        )

        measure(
            "B14",
            "operational_revision_projection",
            journey,
            lambda _: project_revision(
                repo,
                revision,
            ),
            lambda result, _:
                verify_content(
                    result,
                    expected_revision,
                ),
        )

        measure(
            "B15",
            "journey_level_projection",
            journey,
            lambda _: project_journey_snapshot(
                repo,
                journey,
                ids,
                event_ids,
            ),
            lambda result, _:
                verify_content(
                    result,
                    expected_journey,
                ),
        )

    assert file_hash(repo.path) == before_hash


def write_results(output):

    raw_path = output / "latency_samples.csv"

    with raw_path.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=(
                "operation_id",
                "operation",
                "workload",
                "sample",
                "elapsed_ns",
            ),
        )

        writer.writeheader()

        writer.writerows(RAW)

    summary_path = output / "latency_summary.csv"

    with summary_path.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(SUMMARIES[0]),
        )

        writer.writeheader()

        writer.writerows(SUMMARIES)

    payload = {
        "contract_version": "1.0.0",
        "benchmark_type":
            "LOCAL_SEQUENTIAL_PROTOTYPE_LATENCY",

        "measured_at_utc":
            datetime.now(timezone.utc).isoformat(),

        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            text=True,
        ).strip(),

        "python_version": sys.version,

        "platform": platform.platform(),

        "sqlite_version": sqlite3.sqlite_version,

        "feature_release_id": RELEASE,

        "standard_samples": SAMPLES,

        "standard_warmup": WARMUP,

        "transactional_samples": WRITE_SAMPLES,

        "transactional_warmup": WRITE_WARMUP,

        "clock": "time.perf_counter_ns",

        "percentile_method": "nearest_rank_p95",

        "cache_policy": "WARM_PROCESS_OS_CACHE_UNCONTROLLED",

        "garbage_collection_enabled": gc.isenabled(),

        "output_verification_included_in_timing": False,

        "database_copy_included_in_timing": False,

        "concurrent_load_tested": False,

        "production_sla_certified": False,

        "workload_count": len(SUMMARIES),

        "measured_observation_count": len(RAW),

        "raw_samples_sha256": file_hash(raw_path),

        "summary_csv_sha256": file_hash(summary_path),

        "results": SUMMARIES,
    }

    (output / "benchmark_results.json").write_bytes(
        canonical(payload)
    )


if __name__ == "__main__":

    main()
