"""Read-only target feature preview, reusing the competency transformation."""
import argparse
import json
from .cli import preview as competency_preview
from .competency import timestamp
from .targets import TARGET_FEATURE_VERSION, ADDITIONAL_WEIGHT, build_target_features


def preview(release_id):
    import duckdb
    from src.storage.cli import get_release
    from src.storage.olap import execute_sql
    base = competency_preview(release_id)
    directory, manifest = get_release(release_id)
    if any(manifest[k] != v for k,v in base['lineage'].items()):
        raise ValueError('Release lineage mismatch')
    with duckdb.connect(str(directory/'analytics.duckdb'),read_only=True) as conn:
        def read(columns, table):
            return [dict(zip(columns,r)) for r in execute_sql(conn,'SELECT '+', '.join(columns)+' FROM '+table)]
        # The Session 5 view does not restrict role_skills.effective_from.
        # Match the quality gate's cutoff-date semantics explicitly.
        columns = ('journey_id','employee_id','journey_type','target_role_id','skill_id',
                   'target_level','importance_weight','jd_version','effective_from','jd_id','jd_available_at')
        formal = [dict(zip(columns,r)) for r in execute_sql(conn, """
            SELECT j.journey_id, j.employee_id, j.journey_type, j.target_role_id,
                   r.skill_id, r.target_level, r.importance_weight, r.jd_version,
                   CAST(r.effective_from AS VARCHAR), d.jd_id, d.available_at
            FROM employee_journeys j
            JOIN selected_jds v ON j.target_role_id=v.role_id AND j.jd_version=v.jd_version
            JOIN role_skills r ON r.role_id=v.role_id AND r.jd_version=v.jd_version
            JOIN job_descriptions d ON d.role_id=v.role_id AND d.jd_version=v.jd_version
            WHERE CAST(r.effective_from AS DATE) <= CAST(? AS DATE)
              AND CAST(d.effective_from AS DATE) <= CAST(? AS DATE)
              AND d.status='APPROVED'
        """, [timestamp(manifest['decision_cutoff']).date().isoformat()]*2)]
        additional=read(('requirement_id','employee_id','journey_id','skill_id','required_level','source_id','requirement_type','review_status','effective_at','available_at','record_version'),'additional_requirements')
        names=dict(execute_sql(conn,'SELECT skill_id, skill_name FROM skills'))
    result=build_target_features(base['features'],base['planning_status'],formal,additional,manifest['decision_cutoff'],names)
    return dict(lineage=base['lineage'],competency_feature_version=base['feature_version'],half_life_days=base['half_life_days'],
                target_feature_version=TARGET_FEATURE_VERSION,additional_default_weight=ADDITIONAL_WEIGHT,**result)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-id',required=True)
    args=parser.parse_args()
    print(json.dumps(preview(args.release_id),indent=2,allow_nan=False))


if __name__=='__main__':
    main()
