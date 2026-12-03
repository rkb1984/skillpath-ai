"""Baseline capacity and catalog graph features, not a learning-plan optimizer."""
from datetime import date, timedelta
from math import fsum, isfinite
from .competency import timestamp
from .targets import level

PLANNING_FEATURE_VERSION = '1.0.0'


def unique(rows, key):
    result = {}
    for row in rows:
        k = key(row)
        if k in result:
            raise ValueError(f'Duplicate key: {k}')
        result[k] = row
    return result


def hours(value, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0 or (positive and value == 0):
        raise ValueError('Invalid hours')
    return float(value)


def graph_features(modules, mappings, edges, rubrics):
    """Full catalog prerequisites; no assumed completion or proficiency waiver."""
    catalog = unique(modules, lambda r: r['module_id'])
    active = {k:r for k,r in catalog.items() if r['status']=='ACTIVE'}
    selected = unique(rubrics, lambda r:r['module_id'])
    by_module = {k:[] for k in active}
    parents = {k:set() for k in active}
    for (mid,sid), row in unique(mappings,lambda r:(r['module_id'],r['skill_id'])).items():
        if mid not in catalog:
            raise ValueError('Unknown mapped module')
        if mid in active:
            by_module[mid].append(dict(skill_id=sid,expected_exit_level=level(row['expected_exit_level'])))
    for mid, parent in unique(edges,lambda r:(r['module_id'],r['prerequisite_module_id'])):
        if mid not in catalog or parent not in catalog:
            raise ValueError('Unknown prerequisite endpoint')
        if mid in active:
            if parent not in active:
                raise ValueError('Inactive prerequisite of active module')
            parents[mid].add(parent)
    duration = {k:hours(r['duration_hours'],positive=True) for k,r in active.items()}
    memo, visiting = {}, set()
    def visit(mid):
        if mid in visiting:
            raise ValueError('Prerequisite cycle')
        if mid in memo:
            return memo[mid]
        visiting.add(mid)
        ancestors = set()
        depth, path_hours = 0, 0.0
        for p in sorted(parents[mid]):
            closure, d, h = visit(p)
            ancestors.update(closure | {p})
            depth = max(depth,d+1)
            path_hours = max(path_hours,h)
        visiting.remove(mid)
        memo[mid] = ancestors,depth,duration[mid]+path_hours
        return memo[mid]
    out=[]
    for mid in sorted(active):
        r=active[mid]
        rubric=selected.get(mid)
        if rubric is None or rubric['rubric_id']!=r['rubric_id']:
            raise ValueError('Missing or mismatched selected rubric')
        if not by_module[mid]:
            raise ValueError('Missing module skill mapping')
        ancestors,depth,path=visit(mid)
        # Sort by depth then ID: every prerequisite precedes its dependent.
        order=sorted(ancestors|{mid},key=lambda k:(visit(k)[1],k))
        out.append(dict(module_id=mid,module_name=r['module_name'],module_version=r['module_version'],
            duration_hours=duration[mid],rubric_id=rubric['rubric_id'],rubric_version=rubric['rubric_version'],
            skill_mappings=sorted(by_module[mid],key=lambda x:x['skill_id']),
            direct_prerequisite_ids=sorted(parents[mid]),transitive_prerequisite_ids=sorted(ancestors),
            prerequisite_depth=depth,prerequisite_hours=fsum(duration[k] for k in sorted(ancestors)),
            closure_hours=fsum(duration[k] for k in order),critical_path_hours=path,prerequisite_order=order))
    return out


def capacity_features(contexts, availability, cutoff):
    """Calendar-day planning, [max(start, cutoff day), deadline), full buckets only."""
    cutoff=timestamp(cutoff)
    visible=[r for r in availability if timestamp(r['available_at'])<=cutoff]
    indexed=unique(visible,lambda r:(r['employee_id'],r['week_number']))
    by_employee={}
    for (eid,_),r in indexed.items():
        start,end=date.fromisoformat(str(r['week_start'])),date.fromisoformat(str(r['week_end']))
        if (end-start).days!=6:
            raise ValueError('Invalid weekly bucket')
        by_employee.setdefault(eid,[]).append((start,end+timedelta(days=1),r,hours(r['learning_hours'])))
    for buckets in by_employee.values():
        buckets.sort(key=lambda b:b[0])
        if any(a[1]>b[0] for a,b in zip(buckets,buckets[1:])):
            raise ValueError('Overlapping availability buckets')
    out=[]
    for jid,c in sorted(unique(contexts,lambda r:r['journey_id']).items()):
        eid=c['employee_id']
        start=max(cutoff.date(),date.fromisoformat(c['start_date']))
        end=date.fromisoformat(c['target_date'])
        span=max(0,(end-start).days)
        weekly=[]; partial=[]; covered_days=0; cumulative=0.0
        for a,b,r,h in by_employee.get(eid,[]):
            overlap=max(0,(min(b,end)-max(a,start)).days)
            if not overlap:
                continue
            covered_days+=overlap
            lineage=dict(week_number=r['week_number'],week_start=str(a),week_end=str(b-timedelta(days=1)),
                         available_at=timestamp(r['available_at']).isoformat(),record_version=r['record_version'])
            if overlap!=7:
                partial.append(dict(**lineage,bucket_hours=h,overlap_days=overlap))
                continue
            cumulative=fsum((cumulative,h))
            weekly.append(dict(**lineage,learning_hours=h,cumulative_hours=cumulative))
        complete=covered_days==span and not partial
        out.append(dict(journey_id=jid,employee_id=eid,window_start=str(start),deadline_exclusive=str(end),
            calendar_days_to_target=(end-cutoff.date()).days,planning_days=span,full_weeks=len(weekly),
            missing_calendar_days=span-covered_days,partial_weeks=partial,weekly_capacity=weekly,
            full_bucket_capacity_hours=cumulative,deadline_capacity_hours=cumulative if complete else None,
            calendar_complete=complete,deadline_state='PAST_DUE' if end<cutoff.date() else 'DUE_TODAY' if end==cutoff.date() else 'OPEN'))
    return out,fsum(h for eid in sorted(by_employee) for _,_,_,h in by_employee[eid])


def build_planning_features(base, availability, modules, mappings, edges, rubrics):
    """Keep capacity separate from competency; expose catalog-only reference workload."""
    contexts=unique(base['journey_contexts'],lambda r:r['journey_id'])
    blocked={r['journey_id'] for r in base['blocked_journeys']}
    if blocked.intersection(contexts):
        raise ValueError('Blocked journey context')
    rows=unique(base['journey_features'],lambda r:(r['journey_id'],r['skill_id']))
    graph=graph_features(modules,mappings,edges,rubrics)
    by_id={r['module_id']:r for r in graph}
    capacity,total=capacity_features(contexts.values(),availability,base['lineage']['decision_cutoff'])
    caps={r['journey_id']:r for r in capacity}
    actions=[]; scenarios={jid:set() for jid in contexts}; uncovered={jid:[] for jid in contexts}
    for (jid,sid),r in sorted(rows.items()):
        if jid not in contexts or r['employee_id']!=contexts[jid]['employee_id']:
            raise ValueError('Ineligible or mismatched journey feature')
        action=r['development_action']
        if action not in {'DEVELOP','ASSESS','NO_GAP','NOT_REQUIRED'}:
            raise ValueError('Unknown action')
        if action not in {'DEVELOP','ASSESS'}:
            continue
        target=r['target_feature']
        candidates=sorted((m for m in graph if any(s['skill_id']==sid and s['expected_exit_level']>=target['target_level'] for s in m['skill_mappings'])),key=lambda m:(m['closure_hours'],m['module_id']))
        selected=candidates[0] if candidates and action=='DEVELOP' else None
        if action=='DEVELOP':
            if selected:
                scenarios[jid].update(selected['prerequisite_order'])
            else:
                uncovered[jid].append(sid)
        days=caps[jid]['planning_days']
        shortfall=target['weighted_shortfall']
        actions.append(dict(journey_id=jid,employee_id=r['employee_id'],skill_id=sid,skill_name=r['skill_name'],
            development_action=action,target_feature=target,planning_days=days,
            weighted_shortfall_per_week=shortfall*7/days if shortfall is not None and days>0 else None,
            catalog_candidate_ids=[m['module_id'] for m in candidates],
            reference_module_id=selected['module_id'] if selected else None,
            assessment_duration_hours=None))
    summaries=[]
    for jid,c in sorted(contexts.items()):
        selected=sorted(scenarios[jid],key=lambda k:(by_id[k]['prerequisite_depth'],k))
        h=fsum(by_id[k]['duration_hours'] for k in selected)
        cap=caps[jid]['deadline_capacity_hours']
        assess=sum(r['journey_id']==jid and r['development_action']=='ASSESS' for r in actions)
        comparable=cap is not None and not uncovered[jid]
        summaries.append(dict(journey_id=jid,employee_id=c['employee_id'],reference_module_order=selected,
            reference_workload_hours=h,uncovered_development_skills=uncovered[jid],assessment_count=assess,
            assessment_hours_included=False,reference_slack_hours=cap-h if comparable else None,
            reference_utilization=h/cap if comparable and cap>0 else None,
            reference_capacity_status=('INSUFFICIENT_FOR_REFERENCE' if h>cap else 'FITS_REFERENCE_AGGREGATE') if comparable else 'UNKNOWN',
            schedule_feasibility='NOT_EVALUATED'))
    return dict(enterprise_visible_capacity_hours=total,capacity_features=capacity,module_features=graph,
                action_features=actions,reference_workloads=summaries,journey_contexts=[contexts[jid] for jid in sorted(contexts)],
                pending_requirements=base['pending_requirements'],blocked_journeys=base['blocked_journeys'],
                event_policy='BASELINE_ONLY_NO_EVENT_BACKLOG_READ')
