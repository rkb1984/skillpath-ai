"""Deterministic, local feature release publication (not an online store)."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from .competency import timestamp

VERSION = '1.0.0'
# Family -> source checkpoint, primary key, permitted use, field schema.
# s:string, n:number, i:integer, b:boolean, a:array, o:object; ? nullable.
SPECS = {
 'competency': (2,'employee_id skill_id','development evidence', 'employee_id:s skill_id:s proficiency:n? evidence_confidence:n? freshness:n? latest_evidence_age_days:n? evidence_count:i evidence_ids:a evidence_lineage:a status:s'),
 'targets': (3,'journey_id skill_id','development gaps', 'journey_id:s employee_id:s skill_id:s formal_target:i? target_level:i importance_weight:i formal_lineage:o? additional_lineage:a skill_name:s proficiency:n? gap:n? attainment:n? weighted_shortfall:n? status:s evidence_confidence:n? freshness:n? evidence_ids:a evidence_lineage:a'),
 'target_summaries': (3,'journey_id','development context only', 'journey_id:s employee_id:s required_skills:i observed_skills:i unknown_skills:i total_weight:n observed_weight:n weighted_coverage:n? attainment_lower:n? attainment_upper:n? complete_evidence_attainment:n? development_gap_count:i strength_count:i'),
 'journey_features': (4,'journey_id skill_id','transition explanation', 'journey_id:s employee_id:s journey_type:s skill_id:s skill_name:s skill_category:s taxonomy_version:s comparison_basis:s previous_requirement:i? formal_target:i? target_level:i? transition_status:s requirement_delta:i? week1_resolved_target:i? week1_requirement_delta:i? week1_approved_requirement_ids:a current_role_lineage:o? target_feature:o? development_action:s'),
 'journey_contexts': (4,'journey_id','development context', 'journey_id:s employee_id:s journey_type:s current_role_id:s target_role_id:s target_jd_version:s start_date:s target_date:s calendar_days_to_target:i transition_counts:o development_count:i assessment_count:i week1_approved_skill_count:i poc_brief_lineage:a target_summary:o'),
 'capacity': (5,'journey_id','scheduling only', 'journey_id:s employee_id:s window_start:s deadline_exclusive:s calendar_days_to_target:i planning_days:i full_weeks:i missing_calendar_days:i partial_weeks:a weekly_capacity:a full_bucket_capacity_hours:n deadline_capacity_hours:n? calendar_complete:b deadline_state:s'),
 'weekly_capacity': (5,'journey_id week_start','scheduling only', 'journey_id:s employee_id:s week_number:i week_start:s week_end:s available_at:s record_version:s learning_hours:n cumulative_hours:n'),
 'modules': (5,'module_id','catalog dependencies', 'module_id:s module_name:s module_version:s duration_hours:n rubric_id:s rubric_version:s skill_mappings:a direct_prerequisite_ids:a transitive_prerequisite_ids:a prerequisite_depth:i prerequisite_hours:n closure_hours:n critical_path_hours:n prerequisite_order:a'),
 'actions': (5,'journey_id skill_id','development planning only', 'journey_id:s employee_id:s skill_id:s skill_name:s development_action:s target_feature:o planning_days:i weighted_shortfall_per_week:n? catalog_candidate_ids:a reference_module_id:s? assessment_duration_hours:n?'),
 'workloads': (5,'journey_id','reference scenario only', 'journey_id:s employee_id:s reference_module_order:a reference_workload_hours:n uncovered_development_skills:a assessment_count:i assessment_hours_included:b reference_slack_hours:n? reference_utilization:n? reference_capacity_status:s schedule_feasibility:s'),
 'pending': (4,'requirement_id','human review only', 'requirement_id:s journey_id:s employee_id:s skill_id:s required_level:i source_id:s record_version:s effective_at:s available_at:s review_status:s requirement_type:s active_target:i? review_only:b modifies_active_target:b'),
 'blocked': (4,'journey_id','eligibility control', 'journey_id:s employee_id:s planning_status:s'),
}
DOCS={2:'competency_features.md',3:'target_features.md',4:'journey_features.md',5:'planning_features.md'}
TYPES={'s':str,'n':(int,float),'i':int,'b':bool,'a':list,'o':dict}

def canonical(value):
    return (json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode('utf-8')

def digest(data):
    return hashlib.sha256(data).hexdigest()

def require(condition, message):
    if not condition:
        raise ValueError(message)

def registry():
    return {name:dict(source_checkpoint=f'6.{cp}', primary_key=key.split(), permitted_use=use,
        definition_document='docs/architecture/'+DOCS[cp], temporal_context='manifest.metadata.lineage.decision_cutoff', fields={k:dict(type=t[0],nullable=t.endswith('?')) for k,t in (x.split(':') for x in schema.split())})
        for name,(cp,key,use,schema) in SPECS.items()}

def validate_rows(name, rows):
    spec=registry()[name]; fields=spec['fields']; index={}
    require(isinstance(rows,list),f'{name}: expected list')
    for row in rows:
        require(isinstance(row,dict) and set(row)==set(fields),f'{name}: field mismatch')
        for k,f in fields.items():
            v=row[k]; t=f['type']
            valid=(v is None and f['nullable']) or (isinstance(v,TYPES[t]) and (t not in ('i','n') or not isinstance(v,bool)))
            require(valid,f'{name}.{k}: invalid type/null')
            if t in ('i','n') and v is not None:
                require(math.isfinite(v),f'{name}.{k}: nonfinite')
        key=tuple(row[k] for k in spec['primary_key'])
        require(all(v is not None and v!='' for v in key) and key not in index,f'{name}: duplicate or empty key')
        index[key]=row
    return index

def equal(a,b,message):
    require(canonical(a)==canonical(b),message)

def validate(families, lineage):
    require(set(families)==set(SPECS),'Feature family mismatch')
    ix={name:validate_rows(name,rows) for name,rows in families.items()}
    cutoff=timestamp(lineage['decision_cutoff'])
    c,t,j,a=(ix[k] for k in ('competency','targets','journey_features','actions'))
    ctx=ix['journey_contexts']; blocked=ix['blocked']
    require(not set(ctx)&set(blocked),'Blocked active journey')
    for name in ('target_summaries','capacity','workloads'):
        require(set(ix[name])==set(ctx),f'{name}: journey coverage mismatch')
    for name in ('targets','journey_features','actions','capacity','weekly_capacity','target_summaries','workloads','pending'):
        for r in families[name]:
            require((r['journey_id'],) in ctx and ctx[(r['journey_id'],)]['employee_id']==r['employee_id'],f'{name}: journey identity mismatch')
    for r in c.values():
        require(r['status'] in ('UNKNOWN','OBSERVED'),'Invalid competency status')
        require((r['proficiency'] is None)==(r['status']=='UNKNOWN'),'Unknown competency mismatch')
        require(r['evidence_count']==len(r['evidence_ids'])==len(r['evidence_lineage']),'Evidence count mismatch')
        require((r['evidence_count']==0)==(r['status']=='UNKNOWN'),'Evidence status mismatch')
        for e in r['evidence_lineage']:
            require(timestamp(e['effective_at'])<=timestamp(e['available_at'])<=cutoff,'Future evidence')
    for key,r in t.items():
        prior=c.get((r['employee_id'],r['skill_id']))
        require(prior is not None and key in j,'Missing competency or journey feature')
        for field in ('proficiency','evidence_confidence','freshness','evidence_ids','evidence_lineage'):
            equal(r[field],prior[field],'Competency changed downstream')
        equal(j[key]['target_feature'],r,'Journey target mismatch')
        expected='NOT_REQUIRED' if r['target_level']==0 else 'ASSESS' if r['proficiency'] is None else 'DEVELOP' if r['proficiency']<r['target_level'] else 'NO_GAP'
        require(j[key]['development_action']==expected,'Development action mismatch')
        for e in r['additional_lineage']:
            require(e['review_status']=='APPROVED' and timestamp(e['effective_at'])<=timestamp(e['available_at'])<=cutoff,'Invalid approved requirement')
    for key,r in j.items():
        if key not in t: require(r['development_action']=='NOT_REQUIRED','Unrequired skill activated')
        equal(r['target_feature'],t.get(key),'Unexpected journey target')
    require(set(a)=={k for k,r in j.items() if r['development_action'] in ('DEVELOP','ASSESS')},'Planning action coverage mismatch')
    for key,r in a.items():
        equal(r['target_feature'],t[key],'Action target mismatch')
        require(r['development_action']==j[key]['development_action'],'Action classification mismatch')
        require(r['development_action']!='ASSESS' or r['reference_module_id'] is None,'Assessment prescribed training')
        for mid in r['catalog_candidate_ids']:
            require((mid,) in ix['modules'],'Unknown module candidate')
    for key,r in ctx.items():
        equal(r['target_summary'],ix['target_summaries'][key],'Target summary mismatch')
    for r in families['pending']:
        require(r['review_status']=='PENDING' and r['review_only'] and not r['modifies_active_target'],'Pending requirement activated')
        require(timestamp(r['effective_at'])<=timestamp(r['available_at'])<=cutoff,'Future pending requirement')
        require(not any(e['requirement_id']==r['requirement_id'] for x in t.values() for e in x['additional_lineage']),'Pending requirement merged')
    for key,r in ix['capacity'].items():
        rows=[w for w in families['weekly_capacity'] if w['journey_id']==key[0]]
        equal(rows,[dict(w,journey_id=r['journey_id'],employee_id=r['employee_id']) for w in r['weekly_capacity']],'Weekly projection mismatch')
        require(len(rows)==r['full_weeks'],'Weekly count mismatch')
        for w in rows:
            require(timestamp(w['available_at'])<=cutoff,'Future capacity publication')
        require(math.isclose(math.fsum(w['learning_hours'] for w in rows),r['full_bucket_capacity_hours']),'Capacity subtotal mismatch')
        require(r['calendar_complete']==(r['deadline_capacity_hours'] is not None),'Calendar null policy mismatch')
        if r['calendar_complete']:
            require(math.isclose(r['deadline_capacity_hours'],r['full_bucket_capacity_hours']),'Deadline capacity mismatch')
        for i,w in enumerate(rows):
            require(w['learning_hours']>=0 and math.isclose(w['cumulative_hours'],math.fsum(x['learning_hours'] for x in rows[:i+1])),'Cumulative capacity mismatch')
    for r in families['workloads']:
        order=r['reference_module_order']; require(len(set(order))==len(order),'Duplicate workload module')
        seen=set(); hours=[]
        for mid in order:
            m=ix['modules'].get((mid,)); require(m is not None,'Unknown workload module')
            require(set(m['direct_prerequisite_ids'])<=seen,'Invalid prerequisite order')
            seen.add(mid); hours.append(m['duration_hours'])
        require(math.isclose(math.fsum(hours),r['reference_workload_hours']),'Workload mismatch')
        cap=ix['capacity'][(r['journey_id'],)]['deadline_capacity_hours']
        comparable=cap is not None and not r['uncovered_development_skills']
        require(r['reference_slack_hours']==(cap-r['reference_workload_hours'] if comparable else None),'Slack mismatch')
        require(r['reference_utilization']==(r['reference_workload_hours']/cap if comparable and cap>0 else None),'Utilization mismatch')
        require(r['schedule_feasibility']=='NOT_EVALUATED' and not r['assessment_hours_included'],'Unexpected scheduling decision')
    return {name:len(rows) for name,rows in families.items()}

def assemble(c,t,j,p):
    # JSON round trip normalizes tuples from in-memory transformations.
    c,t,j,p=json.loads(canonical([c,t,j,p]))
    lineage=c['lineage']
    for x in (t,j,p):
        equal(x['lineage'],lineage,'Mixed source lineage')
        equal(x['competency_feature_version'],c['feature_version'],'Competency version mismatch')
        equal(x['half_life_days'],c['half_life_days'],'Half life mismatch')
    for x in (j,p):
        for k in ('target_feature_version','additional_default_weight'):
            equal(x[k],t[k],'Target contract mismatch')
    equal(j['journey_feature_version'],p['journey_feature_version'],'Journey contract mismatch')
    for k in ('journey_contexts','pending_requirements','blocked_journeys'):
        equal(j[k],p[k],f'Planning changed {k}')
    equal(t['blocked_journeys'],j['blocked_journeys'],'Blocked controls mismatch')
    pending_fields=('requirement_id','journey_id','employee_id','skill_id','required_level','source_id','record_version','effective_at','available_at','review_status')
    equal(sorted(t['pending_requirements'],key=lambda r:r['requirement_id']),sorted([{k:r[k] for k in pending_fields} for r in j['pending_requirements']],key=lambda r:r['requirement_id']),'Pending controls mismatch')
    require(p['event_policy']=='BASELINE_ONLY_NO_EVENT_BACKLOG_READ','Unexpected event policy')
    require(all(isinstance(v,str) and v for v in (c['feature_version'],t['target_feature_version'],j['journey_feature_version'],p['planning_feature_version'])),'Invalid version')
    families=dict(competency=c['features'],targets=t['target_features'],target_summaries=t['journey_summaries'],journey_features=j['journey_features'],journey_contexts=j['journey_contexts'],capacity=p['capacity_features'],weekly_capacity=[dict(w,journey_id=r['journey_id'],employee_id=r['employee_id']) for r in p['capacity_features'] for w in r['weekly_capacity']],modules=p['module_features'],actions=p['action_features'],workloads=p['reference_workloads'],pending=j['pending_requirements'],blocked=j['blocked_journeys'])
    for name,rows in families.items():
        keys=registry()[name]['primary_key']; rows.sort(key=lambda r:tuple(r[k] for k in keys))
    counts=validate(families,lineage)
    gates={r['journey_id']:r for r in c['planning_status']}
    require(set(gates)=={r['journey_id'] for r in families['journey_contexts']+families['blocked']},'Gate coverage mismatch')
    for r in families['journey_contexts']:
        require(gates[r['journey_id']]['planning_status']=='READY_FOR_REVIEW' and gates[r['journey_id']]['employee_id']==r['employee_id'],'Gate mismatch')
    for r in families['blocked']:
        require(r['planning_status']!='READY_FOR_REVIEW','Invalid blocked status')
        equal(r,gates[r['journey_id']],'Blocked gate mismatch')
    metadata=dict(lineage=lineage,versions=dict(publication=VERSION,competency=c['feature_version'],target=t['target_feature_version'],journey=j['journey_feature_version'],planning=p['planning_feature_version']),parameters=dict(half_life_days=c['half_life_days'],additional_default_weight=t['additional_default_weight'],event_policy=p['event_policy']),enterprise_visible_capacity_hours=p['enterprise_visible_capacity_hours'])
    return families,metadata,counts

def verify(directory):
    directory=Path(directory); manifest=json.loads((directory/'manifest.json').read_bytes())
    identity={k:v for k,v in manifest.items() if k!='feature_release_id'}
    rid='FEAT_'+digest(canonical(identity))
    require(manifest['feature_release_id']==rid and directory.name==rid,'Release identity mismatch')
    expected={'registry.json','validation.json'}|{name+'.json' for name in SPECS}
    require(set(manifest['files'])==expected,'File inventory mismatch')
    require({p.name for p in directory.iterdir()}==expected|{'manifest.json'},'Unexpected release contents')
    for name,h in manifest['files'].items():
        require(digest((directory/name).read_bytes())==h,f'Checksum mismatch: {name}')
    equal(json.loads((directory/'registry.json').read_bytes()),registry(),'Registry mismatch')
    families={n:json.loads((directory/(n+'.json')).read_bytes()) for n in SPECS}
    counts=validate(families,manifest['metadata']['lineage'])
    equal(counts,manifest['counts'],'Count mismatch')
    equal(json.loads((directory/'validation.json').read_bytes()),dict(status='PASS',counts=counts),'Validation report mismatch')
    return manifest

def publish(root,c,t,j,p):
    families,metadata,counts=assemble(c,t,j,p)
    payload={n+'.json':canonical(v) for n,v in families.items()}
    payload['registry.json']=canonical(registry())
    payload['validation.json']=canonical(dict(status='PASS',counts=counts))
    identity=dict(metadata=metadata,counts=counts,files={n:digest(v) for n,v in payload.items()})
    rid='FEAT_'+digest(canonical(identity)); manifest=dict(identity,feature_release_id=rid)
    root=Path(root); root.mkdir(parents=True,exist_ok=True); dest=root/rid
    if dest.exists():
        return verify(dest)
    stage=Path(tempfile.mkdtemp(prefix='.stage-',dir=root))
    try:
        for name,data in payload.items(): (stage/name).write_bytes(data)
        (stage/'manifest.json').write_bytes(canonical(manifest))
        try: os.rename(stage,dest)
        except OSError:
            if not dest.exists(): raise
        return verify(dest)
    finally:
        if stage.exists(): shutil.rmtree(stage)
