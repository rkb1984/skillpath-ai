"""Read-only journey feature preview using the same release as target features."""
import argparse
import json
from .target_cli import preview as target_preview
from .competency import timestamp
from .journeys import JOURNEY_FEATURE_VERSION, build_journey_features


def preview(release_id):
    import duckdb
    from src.storage.cli import get_release
    from src.storage.olap import execute_sql
    base = target_preview(release_id)
    directory, manifest = get_release(release_id)
    if any(manifest[k] != v for k,v in base['lineage'].items()):
        raise ValueError('Release lineage mismatch')
    with duckdb.connect(str(directory/'analytics.duckdb'),read_only=True) as conn:
        def read(columns, table):
            return [dict(zip(columns,r)) for r in execute_sql(conn,'SELECT '+', '.join(columns)+' FROM '+table)]
        journeys=read(('journey_id','employee_id','journey_type','target_role_id','jd_version','start_date','target_date'),'employee_journeys')
        for j in journeys:
            j['start_date'],j['target_date']=str(j['start_date']),str(j['target_date'])
        employees=read(('employee_id','current_role_id'),'employees')
        skills=read(('skill_id','skill_name','category','taxonomy_version'),'skills')
        types=read(('requirement_id','requirement_type'),'additional_requirements')
        docs=read(('source_id','employee_id','source_type','record_version','effective_at','available_at'),'source_documents')
        columns=('role_id','skill_id','target_level','importance_weight','jd_version','effective_from','jd_id','jd_available_at','jd_effective_from')
        day=timestamp(manifest['decision_cutoff']).date().isoformat()
        matrix=[dict(zip(columns,r)) for r in execute_sql(conn,"""
            SELECT r.role_id,r.skill_id,r.target_level,r.importance_weight,r.jd_version,
                   CAST(r.effective_from AS VARCHAR),d.jd_id,d.available_at,CAST(d.effective_from AS VARCHAR)
            FROM selected_jds v JOIN role_skills r ON r.role_id=v.role_id AND r.jd_version=v.jd_version
            JOIN job_descriptions d ON d.role_id=v.role_id AND d.jd_version=v.jd_version
            WHERE d.status='APPROVED' AND CAST(r.effective_from AS DATE)<=CAST(? AS DATE)
              AND CAST(d.effective_from AS DATE)<=CAST(? AS DATE)
        """,[day,day])]
    result=build_journey_features(base,journeys,employees,matrix,skills,types,docs)
    return dict(lineage=base['lineage'],competency_feature_version=base['competency_feature_version'],
                target_feature_version=base['target_feature_version'],half_life_days=base['half_life_days'],
                additional_default_weight=base['additional_default_weight'],journey_feature_version=JOURNEY_FEATURE_VERSION,**result)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-id',required=True)
    args=parser.parse_args()
    print(json.dumps(preview(args.release_id),indent=2,allow_nan=False))


if __name__=='__main__':
    main()
