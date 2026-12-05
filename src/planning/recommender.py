"""Pure prerequisite-aware recommendation, without capacity or scheduling decisions."""
from dataclasses import dataclass
from fractions import Fraction
import json
import math
from src.features.publication import canonical, digest
from src.features.targets import level
from .contracts import PlanningInput, VERSION, FAMILIES, LINEAGE, VERSIONS
from .policies import POLICY_VERSION, effort, selection_key


RECOMMENDATION_VERSION = "1.0.0"


class RecommendationError(ValueError):
    """Malformed decision context; no partial recommendation."""


def check(condition, message):
    if not condition:
        raise RecommendationError(message)


def index(rows, key):
    result = {}
    for row in rows:
        k = row[key]
        check(type(k) is str and bool(k) and k not in result, 'Invalid or duplicate '+key)
        result[k] = row
    return result


def graph(modules):
    """Recompute closure and depth from direct edges; validate published graph."""
    parents = {}
    costs = {mid: effort(m['duration_hours']) for mid,m in modules.items()}
    mappings = {}
    for mid,m in modules.items():
        p = m['direct_prerequisite_ids']
        check(len(p)==len(set(p)) and set(p)<=modules.keys(), 'Invalid prerequisite endpoint')
        parents[mid] = set(p)
        mappings[mid] = index(m['skill_mappings'],'skill_id')
        check(bool(mappings[mid]), 'Missing skill mapping')
        for row in mappings[mid].values(): level(row['expected_exit_level'])
    closure, depth, critical = {}, {}, {}
    remaining = set(modules)
    while remaining:
        ready = sorted(mid for mid in remaining if parents[mid]<=closure.keys())
        check(bool(ready), 'Prerequisite cycle')
        for mid in ready:
            closure[mid] = {mid}.union(*(closure[p] for p in parents[mid]))
            depth[mid] = max((depth[p]+1 for p in parents[mid]),default=0)
            critical[mid] = costs[mid]+max((critical[p] for p in parents[mid]),default=Fraction(0))
        remaining.difference_update(ready)
    order = lambda ids: sorted(ids,key=lambda mid:(depth[mid],mid))
    def total(ids): return sum((costs[mid] for mid in ids),Fraction(0))
    for mid,m in modules.items():
        ancestors=closure[mid]-{mid}
        check(sorted(ancestors)==sorted(m['transitive_prerequisite_ids']) and depth[mid]==m['prerequisite_depth']
              and order(closure[mid])==m['prerequisite_order'], 'Published graph mismatch')
        # Producer uses floating-point fsum; compare its numeric representation.
        for field,expected in [('closure_hours',total(closure[mid])),('prerequisite_hours',total(ancestors)),('critical_path_hours',critical[mid])]:
            check(math.isclose(m[field],float(expected),rel_tol=1e-12,abs_tol=1e-12), 'Published graph hours mismatch')
    return closure, mappings, order, total


@dataclass(frozen=True)
class Recommendation:
    content: bytes

    @property
    def fingerprint(self): return digest(self.content)

    def as_dict(self): return json.loads(self.content)


def recommend(planning_input):
    """Consume adapter-issued input only; no store access, clock or mutable state."""
    try:
        return _recommend(planning_input)
    except RecommendationError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, ZeroDivisionError) as exc:
        raise RecommendationError('Invalid recommendation input') from exc


def _recommend(planning_input):
    check(isinstance(planning_input,PlanningInput) and type(planning_input.content) is bytes, 'PlanningInput bytes required')
    d=planning_input.as_dict()
    check(canonical(d)==planning_input.content and d['contract_version']==VERSION, 'Input contract mismatch')
    check(set(d)=={'feature_release_id','decision_cutoff','activated_at','selection_mode','as_of','lineage',
                   'versions','family','status','rows','journey_id','contract_version','rubrics','rubric_content_sha256'},
          'Input envelope mismatch')
    check(d['family']=='journey' and d['selection_mode']=='SNAPSHOT_REPLAY' and d['as_of'] is None
          and d['versions']==VERSIONS and set(d['lineage'])==LINEAGE
          and d['decision_cutoff']==d['lineage']['decision_cutoff'],'Input context mismatch')
    status=d['status']; rows=d['rows']; jid=d['journey_id']
    # Keep full input provenance outside the capacity-independent decision digest.
    decision=dict(journey_id=jid,status=status,policy_version=POLICY_VERSION,
                  employee_id=None,development_requirements=[],assessment_requests=[],
                  excluded_requirements=[],selected_modules=[],selection_steps=[],
                  uncovered_skill_ids=[],uncovered_requirements=[],covered_skill_ids=[],learning_hours=None,
                  coverage_ratio=None,coverage_status='NOT_APPLICABLE')
    def finish():
        return Recommendation(canonical(dict(contract_version=RECOMMENDATION_VERSION,
            feature_release_id=d['feature_release_id'],lineage=d['lineage'],versions=d['versions'],
            decision_cutoff=d['decision_cutoff'],activated_at=d['activated_at'],selection_mode=d['selection_mode'],
            input_sha256=planning_input.fingerprint,rubric_content_sha256=d['rubric_content_sha256'],
            decision_sha256=digest(canonical(decision)),decision=decision,
            assessment_hours_included=False,schedule_feasibility='NOT_EVALUATED')))
    if status in ('BLOCKED','NOT_FOUND'):
        check(rows=={} and d['rubrics']==[] and d['rubric_content_sha256'] is None,'Ineligible payload')
        return finish()
    check(status=='OK' and set(rows)==FAMILIES,'Invalid actionable families')
    check(len(rows['journey_contexts'])==1,'Journey context count')
    ctx=rows['journey_contexts'][0]; eid=ctx['employee_id']; decision['employee_id']=eid
    check(ctx['journey_id']==jid,'Journey identity mismatch')
    modules=index(rows['modules'],'module_id'); check(bool(modules),'Missing catalog')
    closure,mappings,order,total=graph(modules)
    check(d['rubric_content_sha256']==digest(canonical(d['rubrics'])),'Rubric digest mismatch')
    rubrics=index(d['rubrics'],'module_id')
    check(rubrics.keys()==modules.keys(),'Rubric catalog coverage mismatch')
    for mid,m in modules.items():
        check(all(rubrics[mid][k]==m[k] for k in ('rubric_id','rubric_version')),'Rubric reference mismatch')
    targets=index(rows['targets'],'skill_id'); actions=index(rows['actions'],'skill_id')
    features=index(rows['journey_features'],'skill_id'); competencies=index(rows['competency'],'skill_id')
    check(all(c['employee_id']==eid for c in competencies.values()),'Competency identity mismatch')
    check(targets.keys()<=features.keys(),'Missing journey feature')
    expected_actions=set(); develop={}; coverage={mid:set() for mid in modules}
    for sid,f in sorted(features.items()):
        check(f['journey_id']==jid and f['employee_id']==eid,'Journey feature identity mismatch')
        t=targets.get(sid); check(f['target_feature']==t,'Target projection mismatch')
        action='NOT_REQUIRED'
        if t is not None:
            check(t['journey_id']==jid and t['employee_id']==eid and sid in competencies,'Target identity mismatch')
            p=t['proficiency']; goal=level(t['target_level'])
            check(all(t[k]==competencies[sid][k] for k in ('proficiency','evidence_ids','evidence_lineage','evidence_confidence','freshness')),'Competency projection mismatch')
            if p is not None: level(p)
            action='NOT_REQUIRED' if goal==0 else 'ASSESS' if p is None else 'DEVELOP' if p<goal else 'NO_GAP'
            check(all(x['review_status']=='APPROVED' for x in t['additional_lineage']),'Unapproved requirement')
        check(f['development_action']==action,'Action classification mismatch')
        if action not in ('DEVELOP','ASSESS'):
            decision['excluded_requirements'].append(dict(skill_id=sid,action=action)); continue
        expected_actions.add(sid); a=actions.get(sid)
        check(a is not None and a['journey_id']==jid and a['employee_id']==eid and a['skill_name']==t['skill_name']==f['skill_name'] and a['target_feature']==t
              and a['development_action']==action,'Action projection mismatch')
        candidates={mid for mid in modules if sid in mappings[mid] and mappings[mid][sid]['expected_exit_level']>=goal}
        published=a['catalog_candidate_ids']
        check(len(published)==len(set(published)) and set(published)==candidates,'Candidate coverage mismatch')
        requirement=dict(skill_id=sid,skill_name=a['skill_name'],target_level=goal,proficiency=p,
                         evidence_ids=t['evidence_ids'],target_feature=t,candidate_module_ids=sorted(candidates))
        if action=='ASSESS':
            check(a['reference_module_id'] is None and a['assessment_duration_hours'] is None,'Invalid assessment policy')
            decision['assessment_requests'].append(dict(requirement,assessment_duration_hours=None)); continue
        develop[sid]=requirement
        for mid in candidates: coverage[mid].add(sid)
    check(set(actions)==expected_actions,'Unexpected action rows')
    check(ctx['development_count']==len(develop) and ctx['assessment_count']==len(decision['assessment_requests']),'Action count mismatch')
    decision['development_requirements']=list(develop.values())
    selected=set(); covered=set(); steps=[]
    while True:
        choices=[]
        for mid in sorted(modules):
            added=closure[mid]-selected
            newly=set().union(*(coverage[x] for x in added))-covered
            if coverage[mid]-covered and newly and added:
                cost=total(added)
                choices.append((selection_key(mid,newly,cost),mid,added,newly,cost))
        if not choices: break
        _,mid,added,newly,cost=min(choices,key=lambda x:x[0])
        steps.append(dict(root_module_id=mid,added_module_ids=order(added),newly_covered_skill_ids=sorted(newly),
                          incremental_hours=float(cost),hours_per_new_skill=float(cost/len(newly))))
        selected.update(added); covered.update(newly)
    check(covered==set().union(*(coverage[mid] for mid in selected))==set().union(*coverage.values()), 'Coverage invariant')
    check(all(closure[mid]<=selected for mid in selected),'Closure invariant')
    roots={s['root_module_id'] for s in steps}
    for sequence,mid in enumerate(order(selected),1):
        m=modules[mid]
        decision['selected_modules'].append(dict(module_id=mid,module_name=m['module_name'],module_version=m['module_version'],
            duration_hours=m['duration_hours'],rubric_id=m['rubric_id'],rubric_version=m['rubric_version'],sequence=sequence,
            direct_prerequisite_ids=sorted(m['direct_prerequisite_ids']),covered_skill_ids=sorted(coverage[mid]),
            selected_as_root=mid in roots,required_by_module_ids=sorted(x for x in selected if mid in modules[x]['direct_prerequisite_ids'])))
    decision.update(selection_steps=steps,covered_skill_ids=sorted(covered),uncovered_skill_ids=sorted(develop.keys()-covered),
                    uncovered_requirements=[dict(skill_id=sid,reason='NO_ELIGIBLE_MODULE') for sid in sorted(develop.keys()-covered)],
                    learning_hours=float(total(selected)),coverage_ratio=len(covered)/len(develop) if develop else None,
                    coverage_status=('COMPLETE' if covered==develop.keys() else 'PARTIAL' if covered else 'UNCOVERED') if develop else 'NO_DEVELOPMENT_REQUIRED')
    return finish()
