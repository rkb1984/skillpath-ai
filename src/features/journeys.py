"""Journey interpretation of validated competency targets; development support only."""
from datetime import date
from .competency import timestamp
from .targets import level

JOURNEY_FEATURE_VERSION = '1.0.0'


def unique(rows, key):
    result = {}
    for row in rows:
        k = key(row)
        if k in result:
            raise ValueError(f'Duplicate key: {k}')
        result[k] = row
    return result


def transition(old, new):
    """Absent requirement is not a numerical zero."""
    if old is None and new is None:
        raise ValueError('No requirement on either side')
    if old is None:
        return 'NEW_REQUIREMENT', None
    if new is None:
        return 'REMOVED_REQUIREMENT', None
    delta = level(new) - level(old)
    return ('INCREASED_REQUIREMENT' if delta > 0 else
            'DECREASED_REQUIREMENT' if delta < 0 else 'UNCHANGED_REQUIREMENT'), delta


def build_journey_features(base, journeys, employees, role_rows, skills, requirement_types, documents):
    """Consume one target preview and selected current role matrices from its release."""
    cutoff = timestamp(base['lineage']['decision_cutoff'])
    js = unique(journeys, lambda r: r['journey_id'])
    es = unique(employees, lambda r: r['employee_id'])
    names = unique(skills, lambda r: r['skill_id'])
    summaries = unique(base['journey_summaries'], lambda r: r['journey_id'])
    blocked = unique(base['blocked_journeys'], lambda r: r['journey_id'])
    if set(summaries) & set(blocked):
        raise ValueError('Blocked journey in summaries')
    ts = unique(base['target_features'], lambda r: (r['journey_id'], r['skill_id']))
    for (jid, _), row in ts.items():
        if jid not in summaries or row['employee_id'] != summaries[jid]['employee_id']:
            raise ValueError('Ineligible or mismatched target')
    for row in base['pending_requirements']:
        if row['journey_id'] not in summaries or row['employee_id'] != summaries[row['journey_id']]['employee_id']:
            raise ValueError('Ineligible or mismatched pending requirement')
    matrices = {}
    for row in role_rows:
        if (date.fromisoformat(row['effective_from']) > cutoff.date() or
            date.fromisoformat(row['jd_effective_from']) > cutoff.date() or
            timestamp(row['jd_available_at']) > cutoff):
            continue
        k = (row['role_id'], row['skill_id'])
        if k in matrices:
            raise ValueError(f'Duplicate selected role skill: {k}')
        level(row['target_level'])
        matrices[k] = row
    docs = unique(documents, lambda r: r['source_id'])
    types = unique(requirement_types, lambda r: r['requirement_id'])
    result, pending, overview = [], [], []
    for jid, summary in sorted(summaries.items()):
        j = js[jid]
        eid = j['employee_id']
        if eid != summary['employee_id']:
            raise ValueError('Journey identity mismatch')
        kind = j['journey_type']
        if kind not in ('ONBOARDING', 'PROMOTION', 'POC'):
            raise ValueError('Unsupported journey type')
        current_role = es[eid]['current_role_id']
        target = {s:r for (k,s),r in ts.items() if k == jid}
        if not target:
            raise ValueError('Missing target features')
        old = {s:r for (role,s),r in matrices.items() if role == current_role}
        if kind != 'ONBOARDING' and not old:
            raise ValueError('Missing selected current-role requirements')
        rows = []
        for sid in sorted(set(target) | (set(old) if kind != 'ONBOARDING' else set())):
            t = target.get(sid)
            previous = old.get(sid) if kind != 'ONBOARDING' else None
            formal = t['formal_target'] if t else None
            resolved = t['target_level'] if t else None
            if t and t['formal_lineage']:
                f = t['formal_lineage']
                if (f['target_role_id'], f['jd_version'], f['journey_type']) != (j['target_role_id'],j['jd_version'],kind):
                    raise ValueError('Target JD identity mismatch')
            approved = [r for r in (t['additional_lineage'] if t else []) if r['requirement_type']=='WEEK1_UNSAID']
            if kind == 'ONBOARDING':
                # Separate Week-1-specific changes from other approved extras.
                week1_target = max([r['required_level'] for r in approved] + ([formal] if formal is not None else []), default=None)
                label, delta = transition(formal, resolved)
                week1_delta = (week1_target-formal if formal is not None and week1_target is not None else None)
                before = formal
            else:
                before = previous['target_level'] if previous else None
                label, delta = transition(before, resolved)
                week1_target = week1_delta = None
            rows.append(dict(journey_id=jid, employee_id=eid, journey_type=kind,
                skill_id=sid, skill_name=names[sid]['skill_name'], skill_category=names[sid]['category'],taxonomy_version=names[sid]['taxonomy_version'],
                comparison_basis='FORMAL_TO_RESOLVED' if kind=='ONBOARDING' else 'CURRENT_ROLE_TO_RESOLVED',
                previous_requirement=before, formal_target=formal, target_level=resolved,
                transition_status=label, requirement_delta=delta,
                week1_resolved_target=week1_target, week1_requirement_delta=week1_delta,
                week1_approved_requirement_ids=[r['requirement_id'] for r in approved] if kind=='ONBOARDING' else [],
                current_role_lineage=previous, target_feature=t,
                development_action=('NOT_REQUIRED' if t is None or t['target_level']==0 else
                    'ASSESS' if t['status']=='ASSESSMENT_REQUIRED' else
                    'DEVELOP' if t['status']=='DEVELOPMENT_GAP' else 'NO_GAP')))
        for p in sorted(base['pending_requirements'],key=lambda r:r['requirement_id']):
            if p['journey_id'] != jid:
                continue
            typ = types[p['requirement_id']]['requirement_type']
            existing = target.get(p['skill_id'])
            pending.append(dict(p, requirement_type=typ,
                active_target=existing['target_level'] if existing else None,
                review_only=True, modifies_active_target=False))
        # Metadata only; no raw document text or unapproved inferred skills.
        briefs=[]
        for d in docs.values():
            if kind != 'POC' or d['employee_id']!=eid or d['source_type']!='POC_BRIEF':
                continue
            eff, avail = timestamp(d['effective_at']),timestamp(d['available_at'])
            if avail < eff:
                raise ValueError('Invalid brief chronology')
            if eff <= cutoff and avail <= cutoff:
                briefs.append({k:d[k] for k in ('source_id','source_type','record_version','effective_at','available_at')})
        start, deadline = date.fromisoformat(j['start_date']),date.fromisoformat(j['target_date'])
        if deadline < start:
            raise ValueError('Invalid journey dates')
        result.extend(rows)
        overview.append(dict(journey_id=jid,employee_id=eid,journey_type=kind,current_role_id=current_role,
            target_role_id=j['target_role_id'],target_jd_version=j['jd_version'],start_date=j['start_date'],target_date=j['target_date'],
            calendar_days_to_target=(deadline-cutoff.date()).days,
            transition_counts={k:sum(r['transition_status']==k for r in rows) for k in ('NEW_REQUIREMENT','INCREASED_REQUIREMENT','UNCHANGED_REQUIREMENT','DECREASED_REQUIREMENT','REMOVED_REQUIREMENT')},
            development_count=sum(r['development_action']=='DEVELOP' for r in rows),assessment_count=sum(r['development_action']=='ASSESS' for r in rows),
            week1_approved_skill_count=sum(bool(r['week1_approved_requirement_ids']) for r in rows),
            poc_brief_lineage=sorted(briefs,key=lambda r:r['source_id']),target_summary=summary))
    return dict(journey_features=result,journey_contexts=overview,pending_requirements=pending,
                blocked_journeys=[r for _,r in sorted(blocked.items())])
