"""Write fairness and drift evidence for a pipeline run as JSON.

    python -m scripts.run_fairness_drift_report --run "$DEMO_RUN" --output fairness_drift.json

The run itself is only read. The output includes the drift triggers twice,
once for the run as it is and once with data/scenarios/drift_scenario.json
layered on top, so the JD, promotion-bar and new-stack triggers can be
seen. Pass --baseline-release to also compare feature releases between
two runs.
"""
import argparse
import json
from datetime import date
from pathlib import Path

from dashboard.services.fairness_drift_service import build_drift, build_fairness
from dashboard.services.runtime_context import load_runtime_context


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", required=True, help="pipeline run directory")
    parser.add_argument("--output", required=True, help="where to write the JSON")
    parser.add_argument("--baseline-release", help="feature release folder of an earlier run")
    parser.add_argument("--as-of", default=date.today().isoformat())
    args = parser.parse_args(argv)

    context = load_runtime_context(Path(args.run).expanduser())
    baseline = Path(args.baseline_release).expanduser() if args.baseline_release else None

    report = {
        "run": context.run_directory.name,
        "feature_release_id": context.feature_release_id,
        "decision_cutoff": context.decision_cutoff,
        "fairness": build_fairness(context),
        "drift": build_drift(context, baseline_release=baseline, as_of=args.as_of),
        "drift_with_scenario": build_drift(
            context, baseline_release=baseline, scenario=True, as_of=args.as_of
        ),
    }

    output = Path(args.output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    summary = report["fairness"]["summary"]
    print(f"fairness: {summary['counterfactual_passed']}/{summary['counterfactual_checks']} "
          f"counterfactual checks passed, fair={summary['fair']}")
    print(f"drift: {len(report['drift']['triggers'])} trigger(s); "
          f"with scenario: {len(report['drift_with_scenario']['triggers'])}")
    print(f"written to {output}")


if __name__ == "__main__":
    main()
