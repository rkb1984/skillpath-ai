"""Read-only competency feature preview for a corrected storage release."""
import argparse
import json

from .competency import FEATURE_VERSION, HALF_LIFE_DAYS, build_features


def preview(release_id):
    import duckdb
    from src.storage.cli import get_release
    from src.storage.olap import execute_sql

    directory, manifest = get_release(release_id)
    if manifest['quality_version'] != '1.0.1':
        raise ValueError('Checkpoint 6.2 requires quality version 1.0.1')
    cutoff = manifest['decision_cutoff']
    with duckdb.connect(str(directory / 'analytics.duckdb'), read_only=True) as conn:
        employees = [r[0] for r in execute_sql(conn, 'SELECT employee_id FROM employees')]
        skills = [r[0] for r in execute_sql(conn, 'SELECT skill_id FROM skills')]
        columns = ('evidence_id', 'employee_id', 'skill_id', 'proficiency_level',
                   'confidence', 'source_id', 'record_version', 'effective_at',
                   'available_at', 'review_status')
        evidence = [dict(zip(columns, r)) for r in execute_sql(
            conn, 'SELECT ' + ', '.join(columns) + ' FROM skill_evidence')]
        eligibility = execute_sql(conn, 'SELECT journey_id, employee_id, planning_status FROM planning_status ORDER BY journey_id')
    features = build_features(employees, skills, evidence, cutoff)
    return dict(lineage={k: manifest[k] for k in ('storage_release_id', 'quality_run_id',
                'bronze_snapshot_id', 'dataset_version', 'quality_version', 'storage_version', 'decision_cutoff', 'silver_content_sha256')},
                feature_version=FEATURE_VERSION, half_life_days=HALF_LIFE_DAYS,
                summary=dict(rows=len(features), observed=sum(r['status']=='OBSERVED' for r in features),
                             unknown=sum(r['status']=='UNKNOWN' for r in features)),
                planning_status=[dict(zip(('journey_id','employee_id','planning_status'), r)) for r in eligibility],
                features=features)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-id', required=True)
    args = parser.parse_args()
    print(json.dumps(preview(args.release_id), indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
