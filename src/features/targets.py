"""Versioned learning-development target and gap transformations."""
from math import fsum, isfinite
from datetime import date
from .competency import timestamp

TARGET_FEATURE_VERSION = '1.0.0'
ADDITIONAL_WEIGHT = 1


def level(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or not 0 <= value <= 5:
        raise ValueError('Invalid competency level')
    return value


def build_target_features(competencies, eligibility, formal, additional, cutoff, skill_names):
    """Pure transform; no scheduling inputs, no employment decisions."""
    cutoff = timestamp(cutoff)
    def index(rows, key):
        result = {}
        for row in rows:
            k = key(row)
            if k in result:
                raise ValueError(f'Duplicate key: {k}')
            result[k] = row
        return result
    current = index(competencies, lambda r: (r['employee_id'], r['skill_id']))
    gates = index(eligibility, lambda r: r['journey_id'])
    targets = {}
    pending = []
    def eligible(row):
        gate = gates.get(row['journey_id'])
        if gate is None or gate['employee_id'] != row['employee_id']:
            raise ValueError('Journey identity mismatch')
        return gate['planning_status'] == 'READY_FOR_REVIEW'
    for r in formal:
        if not eligible(r):
            continue
        if date.fromisoformat(r['effective_from']) > cutoff.date() or timestamp(r['jd_available_at']) > cutoff:
            continue
        key = (r['journey_id'], r['skill_id'])
        if key in targets:
            raise ValueError('Duplicate formal target')
        weight = r['importance_weight']
        if isinstance(weight, bool) or not isinstance(weight, int) or weight <= 0:
            raise ValueError('Invalid importance weight')
        targets[key] = dict(journey_id=r['journey_id'], employee_id=r['employee_id'], skill_id=r['skill_id'],
                            formal_target=level(r['target_level']), target_level=r['target_level'], importance_weight=weight,
                            formal_lineage={k:r[k] for k in ('target_role_id','jd_version','journey_type','effective_from','jd_id','jd_available_at')}, additional_lineage=[])
    # Every eligible journey must have a selected formal JD before extras are merged.
    for jid, gate in gates.items():
        if gate['planning_status'] == 'READY_FOR_REVIEW' and not any(k[0] == jid for k in targets):
            raise ValueError(f'Missing formal targets: {jid}')
    seen = set()
    for r in sorted(additional, key=lambda r:r['requirement_id']):
        if not eligible(r):
            continue
        effective, available = timestamp(r['effective_at']), timestamp(r['available_at'])
        if available < effective:
            raise ValueError('Invalid requirement chronology')
        if effective > cutoff or available > cutoff:
            continue
        if r['requirement_id'] in seen:
            raise ValueError('Duplicate visible requirement ID')
        seen.add(r['requirement_id'])
        if r['skill_id'] not in skill_names:
            raise ValueError('Unknown requirement skill')
        if r['review_status'] == 'PENDING':
            pending.append({k:r[k] for k in ('requirement_id','journey_id','employee_id','skill_id','required_level','source_id','record_version','effective_at','available_at','review_status')})
            continue
        if r['review_status'] != 'APPROVED':
            continue
        required = level(r['required_level'])
        key = (r['journey_id'],r['skill_id'])
        if key not in targets:
            targets[key] = dict(journey_id=r['journey_id'], employee_id=r['employee_id'], skill_id=r['skill_id'],
                                formal_target=None,target_level=required,importance_weight=ADDITIONAL_WEIGHT,
                                formal_lineage=None,additional_lineage=[])
        t = targets[key]
        t['target_level'] = max(t['target_level'],required)
        t['additional_lineage'].append({k:r[k] for k in ('requirement_id','source_id','record_version','required_level','effective_at','available_at','review_status','requirement_type')})
    rows = []
    for key,t in sorted(targets.items()):
        c = current[(t['employee_id'],t['skill_id'])]
        p = c['proficiency']
        if p is not None:
            level(p)
        target = t['target_level']
        gap = None if p is None else max(0,target-p)
        attainment = None if p is None or target == 0 else min(1,p/target)
        status = ('NO_POSITIVE_TARGET' if target == 0 else 'ASSESSMENT_REQUIRED' if p is None else
                  'DEVELOPMENT_GAP' if gap > 0 else 'ABOVE_TARGET' if p > target else 'MEETS_TARGET')
        rows.append(dict(t,skill_name=skill_names[t['skill_id']],proficiency=p,gap=gap,attainment=attainment,
                         weighted_shortfall=None if attainment is None else t['importance_weight']*(1-attainment),
                         status=status,evidence_confidence=c['evidence_confidence'],freshness=c['freshness'],
                         evidence_ids=c['evidence_ids'],evidence_lineage=c['evidence_lineage']))
    summaries=[]
    for jid, gate in sorted(gates.items()):
        if gate['planning_status'] != 'READY_FOR_REVIEW':
            continue
        required=[r for r in rows if r['journey_id']==jid and r['target_level']>0]
        known=[r for r in required if r['attainment'] is not None]
        total=fsum(r['importance_weight'] for r in required)
        covered=fsum(r['importance_weight'] for r in known)
        lower=fsum(r['importance_weight']*r['attainment'] for r in known)/total if total else None
        coverage=covered/total if total else None
        upper=min(1,lower+(1-coverage)) if total else None
        summaries.append(dict(journey_id=jid,employee_id=gate['employee_id'],required_skills=len(required),
                              observed_skills=len(known),unknown_skills=len(required)-len(known),total_weight=total,
                              observed_weight=covered,weighted_coverage=coverage,attainment_lower=lower,attainment_upper=upper,
                              complete_evidence_attainment=lower if total and covered==total else None,
                              development_gap_count=sum(r['status']=='DEVELOPMENT_GAP' for r in required),
                              strength_count=sum(r['status'] in ('MEETS_TARGET','ABOVE_TARGET') for r in required)))
    return dict(target_features=rows,journey_summaries=summaries,pending_requirements=pending,
                blocked_journeys=[r for _,r in sorted(gates.items()) if r['planning_status']!='READY_FOR_REVIEW'])
