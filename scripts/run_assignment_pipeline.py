"""Isolated end-to-end SkillPath AI academic pipeline."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter


PROJECT = Path(__file__).resolve().parents[1]
CUTOFF = "2026-12-07T09:00:00+05:30"


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def extract_id(text, prefix, length):
    pattern = rf"\b{prefix}_[a-f0-9]{{{length}}}\b"
    matches = set(re.findall(pattern, text))
    if len(matches) != 1:
        raise ValueError(
            f"Expected one {prefix} identifier; found {len(matches)}"
        )
    return matches.pop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()

    root = args.workspace.resolve()

    if root == PROJECT or PROJECT in root.parents:
        parser.error("Workspace must be outside the repository")

    root.mkdir(parents=True, exist_ok=False)

    workspace = root / "workspace"
    workspace.mkdir()

    logs = root / "logs"
    logs.mkdir()

    report = {
        "status": "RUNNING",
        "decision_cutoff": CUTOFF,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "source_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT,
            text=True,
        ).strip(),
        "stages": [],
        "versions": {},
        "llm_required": False,
    }

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(workspace)

    def stage(name, command, stdin=None):
        started = perf_counter()

        record = {
            "stage": name,
            "status": "RUNNING",
        }

        report["stages"].append(record)

        stdout = logs / f"{name}.stdout"
        stderr = logs / f"{name}.stderr"

        print(f"START: {name}", flush=True)

        try:
            result = subprocess.run(
                command,
                cwd=workspace,
                env=env,
                input=stdin,
                capture_output=True,
                text=True,
                timeout=600,
            )

            stdout.write_text(result.stdout)
            stderr.write_text(result.stderr)

            record["return_code"] = result.returncode

            if result.returncode != 0:
                raise RuntimeError(f"Stage failed: {name}")

            record["status"] = "SUCCESS"

            print(f"PASS: {name}", flush=True)

            return result.stdout

        except Exception as exc:
            record["status"] = "FAILED"
            record["error_type"] = type(exc).__name__
            raise

        finally:
            record["duration_seconds"] = round(
                perf_counter() - started, 6
            )

            write_json(root / "pipeline-report.json", report)

    def module(name, target, *parameters, stdin=None):
        return stage(
            name,
            [sys.executable, "-B", "-m", target, *parameters],
            stdin=stdin,
        )

    try:
        for directory in ("src", "config", "data/source"):
            shutil.copytree(
                PROJECT / directory,
                workspace / directory,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )

        # Verify execution is genuinely isolated.
        stage("00_isolation", [
            sys.executable, "-B", "-c",
            "from pathlib import Path; "
            "from src.data_generation.common import PROJECT_ROOT; "
            "assert Path(PROJECT_ROOT).resolve() == Path.cwd().resolve()"
        ])

        text = module(
            "01_ingestion", "src.ingestion.cli", "batch"
        )

        snapshot = extract_id(text, "SNAP", 64)
        report["versions"]["bronze_snapshot_id"] = snapshot

        text = module(
            "02_quality", "src.quality.cli",
            "--snapshot-id", snapshot,
            "--cutoff", CUTOFF,
        )

        quality = extract_id(text, "QUALITY", 32)
        report["versions"]["quality_run_id"] = quality

        text = module(
            "03_storage", "src.storage.cli",
            "build", "--quality-run-id", quality,
        )

        storage = extract_id(text, "STORE", 32)
        report["versions"]["storage_release_id"] = storage

        text = module(
            "04_features", "src.features.publication_cli",
            "build", "--release-id", storage,
        )

        release = extract_id(text, "FEAT", 64)
        report["versions"]["feature_release_id"] = release

        module(
            "05_offline_store", "src.feature_store.offline_cli",
            "build", "--feature-release-id", release,
        )

        module(
            "06_online_store", "src.feature_store.online_cli",
            "build", "--feature-release-id", release,
        )

        module(
            "07_activation", "src.feature_store.unified_cli",
            "activate", "--feature-release-id", release,
        )

        module(
            "08_feature_audit", "src.feature_store.audit",
            "--feature-release-id", release,
        )

        env["FEATURE_RELEASE_ID"] = release

        planning = """
import os
import json
from pathlib import Path

from src.planning.inputs import load_planning_input
from src.planning.recommender import recommend
from src.planning.evaluation import build_evaluation
from src.planning.scheduler import schedule_batch
from src.planning.schedule_validation import validate_batch
from src.planning.repository import PlanRepository
from src.planning.events import load_schedule_events

release = os.environ["FEATURE_RELEASE_ID"]
journeys = ("J001", "J002", "J003")

items = []

for journey in journeys:
    p = load_planning_input(release, journey, backend="online")
    r = recommend(p)
    e = build_evaluation(p, r)
    items.append((p, r, e))

drafts = schedule_batch(items)
validate_batch(items, drafts)

repo = PlanRepository(Path.cwd() / "operational")

saved = repo.save_batch(
    items, drafts,
    request_id="ASSIGNMENT_BASELINE",
    expected_parents={j: None for j in journeys},
    actor="demo-planner",
    role="PLANNER",
    reason="Academic baseline calculation",
)

routes = {}
summary = []

for draft in drafts:
    schedule = draft.as_dict()["schedule"]
    journey = schedule["journey_id"]
    revision = saved[journey]["revision_id"]
    feasibility = schedule["full_feasibility"]

    repo.transition(
        revision, action="SUBMIT",
        request_id="SUBMIT_" + journey,
        actor="demo-planner", role="PLANNER",
        reason="Simulated human submission",
    )

    action = "REJECT" if feasibility == "INFEASIBLE" else "APPROVE"

    repo.transition(
        revision, action=action,
        request_id="REVIEW_" + journey,
        actor="demo-manager", role="MANAGER",
        reason="Simulated human declaration",
        acknowledge_unknown=(
            action == "APPROVE" and feasibility == "UNKNOWN"
        ),
    )

    routes[schedule["employee_id"]] = revision

    summary.append({
        "journey_id": journey,
        "revision_id": revision,
        "status": repo.get(revision)["status"],
        "full_feasibility": feasibility,
    })

Path("routes.json").write_text(json.dumps(routes, indent=2))
Path("baseline.json").write_text(json.dumps(summary, indent=2))

events = load_schedule_events(
    "data/source/schedules/schedule_events.json"
)

assert len(events) == 3

with Path("events.jsonl").open("w") as output:
    for event in events:
        raw = event.as_dict()
        assert event.employee_id in routes

        output.write(json.dumps({
            "event": raw,
            "received_at": raw["event_timestamp"],
            "as_of": raw["event_timestamp"],
            "work_evidence": [],
        }) + "\\n")

print(json.dumps(summary, indent=2))
"""

        stage(
            "09_learning_planning",
            [sys.executable, "-B", "-c", planning],
        )

        messages = (workspace / "events.jsonl").read_text()

        for name in ("10_event_delivery", "11_event_replay"):
            module(
                name, "src.orchestration.event_listener",
                "--database-dir", str(workspace / "operational"),
                "--routes", str(workspace / "routes.json"),
                stdin=messages,
            )

        text = module(
            "12_monitoring", "src.orchestration.event_monitor",
            str(logs / "10_event_delivery.stdout"),
            str(logs / "11_event_replay.stdout"),
        )

        monitoring = json.loads(text)

        assert monitoring["total_deliveries"] == 6
        assert monitoring["successful_receipts"] == 6
        assert monitoring["unique_confirmed_events"] == 3
        assert monitoring["repeated_receipts"] == 3
        assert monitoring["unique_revisions"] == 3
        assert monitoring["automatic_approvals"] == 0
        assert monitoring["unallocated_learning_hours"] == 25

        report["monitoring"] = monitoring
        report["status"] = "SUCCESS"

    except Exception as exc:
        report["status"] = "FAILED"
        report["error_type"] = type(exc).__name__
        print(f"PIPELINE FAILED: {type(exc).__name__}", file=sys.stderr)
        raise

    finally:
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        report["total_stage_seconds"] = round(
            sum(x.get("duration_seconds", 0)
                for x in report["stages"]), 6
        )
        write_json(root / "pipeline-report.json", report)

    print(json.dumps(report, indent=2))
    print("END-TO-END PIPELINE: PASS")


if __name__ == "__main__":
    main()
