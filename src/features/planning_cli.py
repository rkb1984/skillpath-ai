"""Read-only baseline planning feature preview."""
import argparse
import json
from .journey_cli import preview as journey_preview
from .planning import PLANNING_FEATURE_VERSION, build_planning_features


def preview(release_id):
    import duckdb
    from src.storage.cli import get_release
    from src.storage.olap import execute_sql
    base=journey_preview(release_id)
    directory,manifest=get_release(release_id)
    if any(manifest[k]!=v for k,v in base['lineage'].items()):
        raise ValueError('Release lineage mismatch')
    with duckdb.connect(str(directory/'analytics.duckdb'),read_only=True) as conn:
        def read(columns,table):
            return [dict(zip(columns,r)) for r in execute_sql(conn,'SELECT '+', '.join(columns)+' FROM '+table)]
        availability=read(('employee_id','week_number','week_start','week_end','learning_hours','available_at','record_version'),'availability')
        modules=read(('module_id','module_name','duration_hours','module_version','rubric_id','status'),'learning_modules')
        mappings=read(('module_id','skill_id','expected_exit_level'),'module_skills')
        edges=read(('module_id','prerequisite_module_id'),'module_prerequisites')
        rubrics=read(('module_id','rubric_id','rubric_version'),'active_module_rubrics')
    result=build_planning_features(base,availability,modules,mappings,edges,rubrics)
    return dict(lineage=base['lineage'],competency_feature_version=base['competency_feature_version'],
        target_feature_version=base['target_feature_version'],journey_feature_version=base['journey_feature_version'],
        half_life_days=base['half_life_days'],additional_default_weight=base['additional_default_weight'],
        planning_feature_version=PLANNING_FEATURE_VERSION,**result)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-id',required=True)
    args=parser.parse_args()
    print(json.dumps(preview(args.release_id),indent=2,allow_nan=False))


if __name__=='__main__':
    main()
