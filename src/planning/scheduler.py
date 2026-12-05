"""Deterministic serial finite-capacity learning drafts; no execution authority."""
from dataclasses import dataclass
import json
from src.features.publication import canonical,digest
from .schedule_validation import batch_context, provenance, scope_digest, validate_batch, ScheduleError


@dataclass(frozen=True)
class ScheduleDraft:
    content: bytes

    @property
    def fingerprint(self):
        return digest(self.content)

    def as_dict(self):
        return json.loads(self.content)


def schedule_batch(items):
    """Explicit complete relevant journey batch; reject overlapping employee windows.

    Completeness is a caller responsibility; this pure function does not reserve
    capacity or discover other operational journeys.
    """
    try:
        items=list(items); contexts=batch_context(items); scope=scope_digest(items)
        drafts=[]
        for item,c in zip(items,contexts):
            s=_allocate(c)
            drafts.append(ScheduleDraft(canonical(dict(provenance(item,scope),schedule=s,schedule_sha256=digest(canonical(s))))))
        validate_batch(items,drafts)
        return drafts
    except ScheduleError:
        raise
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as exc:
        raise ScheduleError('Invalid scheduling context') from exc


def _allocate(c):
    ev=c['evaluation']; eligible=c['status']=='OK'; allocations=[]; modules=[]
    weeks=[dict(w,allocated_minutes=0,unused_minutes=w['capacity_minutes']) for w in c['weeks']]
    pos=0; sequence=0; completed={}
    for m in c['modules']:
        remaining=m['required_minutes']; first=None; last=None
        while remaining and pos<len(weeks):
            w=weeks[pos]; n=min(remaining,w['unused_minutes'])
            if n:
                sequence+=1; first=first or w['week_start']; last=w['week_start']
                allocations.append(dict(module_id=m['module_id'],week_start=last,minutes=n,within_week_sequence=sequence))
                remaining-=n; w['allocated_minutes']+=n; w['unused_minutes']-=n
            if not w['unused_minutes']:
                pos+=1; sequence=0
        if not remaining: completed[m['module_id']]=last
        modules.append(dict(m,allocated_minutes=m['required_minutes']-remaining,unallocated_minutes=remaining,first_week=first,completion_week=completed.get(m['module_id'])))
    milestones=[dict(evaluation_id=m['evaluation_id'],module_id=m['module_id'],rubric_sha256=m['rubric_sha256'],assessment_duration_hours=None,scheduled_week=None,earliest_learning_completion_week=completed.get(m['module_id']),timing_status='PROVISIONAL',review_status='NOT_STARTED',prerequisite_pass_evaluation_ids=m['prerequisite_pass_evaluation_ids'],learning_progression_status=m['learning_progression_status'],conditional_planning_allowed=True,eligible_for_execution=False) for m in ev['module_evaluations']]
    required=sum(m['required_minutes'] for m in modules); allocated=sum(m['allocated_minutes'] for m in modules); remaining=required-allocated
    unknown=ev['unknown_effort_count']
    learning_status='NOT_APPLICABLE' if not eligible else 'ALLOCATED' if not remaining else 'SHORTAGE' if not c['missing_calendar_days'] else 'UNKNOWN_CAPACITY'
    exceptions=[]
    if eligible:
        if c['missing_calendar_days']: exceptions.append('MISSING_CAPACITY_DAYS')
        if c['partial_weeks']: exceptions.append('PARTIAL_WEEKS_EXCLUDED')
        if remaining: exceptions.append('UNALLOCATED_LEARNING')
        if unknown: exceptions.append('UNKNOWN_ASSESSMENT_EFFORT')
        if ev['independent_assessments']: exceptions.append('DIAGNOSTIC_DESIGN_REQUIRED')
        if ev['coverage_status'] in ('PARTIAL','UNCOVERED'): exceptions.append('UNCOVERED_DEVELOPMENT_REQUIREMENTS')
    full='NOT_APPLICABLE' if not eligible else 'INFEASIBLE' if (remaining and not c['missing_calendar_days']) or ev['coverage_status'] in ('PARTIAL','UNCOVERED') else 'UNKNOWN' if remaining or unknown else 'FEASIBLE'
    return dict({k:c[k] for k in ('journey_id','employee_id','status','window_start','deadline_exclusive','partial_weeks','missing_calendar_days','calendar_complete')},
        allocations=allocations,modules=modules,weeks=weeks,module_evaluation_milestones=milestones,
        independent_assessments=ev['independent_assessments'],unknown_effort_count=unknown,assessment_duration_hours=ev['assessment_duration_hours'],
        required_minutes=required if eligible else None,allocated_minutes=allocated if eligible else None,unallocated_minutes=remaining if eligible else None,
        known_capacity_minutes=sum(w['capacity_minutes'] for w in weeks) if eligible else None,learning_allocation_status=learning_status,
        full_feasibility=full,exceptions=exceptions,coverage_status=ev['coverage_status'],conditional_only=True,capacity_reserved=False)
