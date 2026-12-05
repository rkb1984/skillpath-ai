"""Independent schedule invariants; never calls the allocation algorithm."""
from datetime import date, datetime, timedelta
from fractions import Fraction
import math
from src.features.publication import canonical, digest
from .contracts import PlanningInput
from .recommender import recommend
from .evaluation import build_evaluation

VERSION = '1.0.0'
POLICY = 'SERIAL_FULL_WEEK_CONDITIONAL'


class ScheduleError(ValueError):
    """Invalid context or schedule, distinct from valid shortage."""


def require(ok, message):
    if not ok:
        raise ScheduleError(message)


def minutes(value):
    require(type(value) in (int, float) and math.isfinite(value), 'Invalid hours')
    n = Fraction(str(value)) * 60
    require(n >= 0 and n.denominator == 1, 'Hours not nonnegative exact minutes')
    return int(n)


def day(value):
    d = date.fromisoformat(value)
    require(str(d) == value, 'Noncanonical date')
    return d


def instant(value):
    d = datetime.fromisoformat(value)
    require(d.utcoffset() is not None, 'Timezone required')
    return d


def context(p, r, e):
    """Normalize trusted upstream contracts, including independent calendar checks."""
    require(isinstance(p, PlanningInput) and type(p.content) is bytes, 'PlanningInput required')
    require(recommend(p).content == r.content, 'Recommendation mismatch')
    require(build_evaluation(p, r).content == e.content, 'Evaluation mismatch')
    data, rec, ev = p.as_dict(), r.as_dict()['decision'], e.as_dict()['evaluation']
    result = dict(journey_id=rec['journey_id'], employee_id=rec['employee_id'], status=rec['status'],
                  window_start=None, deadline_exclusive=None, weeks=[], partial_weeks=[],
                  missing_calendar_days=None, calendar_complete=None, modules=[], evaluation=ev)
    if rec['status'] != 'OK':
        return result
    rows = data['rows']; c, = rows['capacity']; j, = rows['journey_contexts']
    start = max(day(j['start_date']), instant(data['decision_cutoff']).date())
    end = day(j['target_date']); span = max(0, (end-start).days)
    require(c['window_start'] == str(start) and c['deadline_exclusive'] == str(end), 'Window mismatch')
    require(c['journey_id'] == rec['journey_id'] and c['employee_id'] == rec['employee_id'], 'Calendar identity')
    require(c['planning_days'] == span, 'Planning days mismatch')
    require(c['deadline_state'] == ('PAST_DUE' if end < instant(data['decision_cutoff']).date() else 'DUE_TODAY' if end == instant(data['decision_cutoff']).date() else 'OPEN'), 'Deadline state mismatch')
    require(rows['weekly_capacity'] == [dict(w, journey_id=c['journey_id'], employee_id=c['employee_id']) for w in c['weekly_capacity']], 'Weekly projection mismatch')
    intervals, weeks, partials, numbers = [], [], [], set()
    cumulative = 0
    for partial, records in ((False, c['weekly_capacity']), (True, c['partial_weeks'])):
        for w in records:
            a, b = day(w['week_start']), day(w['week_end']) + timedelta(days=1)
            require((b-a).days == 7, 'Invalid week length')
            require(instant(w['available_at']) <= instant(data['decision_cutoff']), 'Future capacity')
            require(type(w['week_number']) is int and w['week_number'] not in numbers, 'Duplicate week number')
            numbers.add(w['week_number'])
            overlap = (min(b,end)-max(a,start)).days
            require(0 < overlap <= 7, 'Week outside window')
            intervals.append((a,b,overlap))
            if partial:
                require(overlap < 7 and w['overlap_days'] == overlap, 'Invalid partial week')
                partials.append(dict(week_start=str(a), week_end=w['week_end'], overlap_days=overlap,
                                     source_capacity_minutes=minutes(w['bucket_hours'])))
            else:
                require(overlap == 7, 'Partial week cannot allocate')
                n = minutes(w['learning_hours']); cumulative += n
                require(math.isclose(w['cumulative_hours'], cumulative/60, rel_tol=1e-12, abs_tol=1e-12), 'Cumulative capacity mismatch')
                weeks.append(dict(week_start=str(a), week_end=w['week_end'], capacity_minutes=n,
                                  capacity_status='OBSERVED_ZERO' if n == 0 else 'KNOWN'))
    intervals.sort()
    require(all(a[1] <= b[0] for a,b in zip(intervals,intervals[1:])), 'Overlapping calendar buckets')
    require(weeks == sorted(weeks,key=lambda w:w['week_start']), 'Unordered weeks')
    missing = span-sum(x[2] for x in intervals)
    complete = missing == 0 and not partials
    require(c['missing_calendar_days'] == missing and c['calendar_complete'] is complete and c['full_weeks'] == len(weeks), 'Calendar completeness mismatch')
    require(math.isclose(c['full_bucket_capacity_hours'],cumulative/60,rel_tol=1e-12,abs_tol=1e-12), 'Capacity subtotal mismatch')
    require((c['deadline_capacity_hours'] is None and not complete) or (complete and c['deadline_capacity_hours'] is not None and math.isclose(c['deadline_capacity_hours'],cumulative/60,rel_tol=1e-12,abs_tol=1e-12)), 'Deadline capacity mismatch')
    mods = [dict(module_id=m['module_id'], required_minutes=minutes(m['duration_hours']),
                 prerequisite_ids=m['direct_prerequisite_ids']) for m in rec['selected_modules']]
    require(all(m['required_minutes'] > 0 for m in mods), 'Nonpositive duration')
    require(math.isclose(rec['learning_hours'],sum(m['required_minutes'] for m in mods)/60,rel_tol=1e-12,abs_tol=1e-12), 'Learning subtotal mismatch')
    result.update(window_start=str(start), deadline_exclusive=str(end), weeks=weeks,
                  partial_weeks=sorted(partials,key=lambda w:w['week_start']), missing_calendar_days=missing,
                  calendar_complete=complete, modules=mods)
    return result


def batch_context(items):
    """Require an explicit batch; caller must supply all relevant active journeys."""
    require(bool(items), 'Explicit nonempty journey batch required')
    contexts = [context(*item) for item in items]
    require(len({c['journey_id'] for c in contexts}) == len(contexts), 'Duplicate journey')
    require(len({item[0].as_dict()['feature_release_id'] for item in items}) == 1, 'Mixed feature releases')
    require(len({canonical({k:item[0].as_dict()[k] for k in ('lineage','versions','decision_cutoff','activated_at','selection_mode')}) for item in items}) == 1, 'Mixed snapshot context')
    active = [c for c in contexts if c['status']=='OK']
    for i,a in enumerate(active):
        for b in active[i+1:]:
            require(a['employee_id'] != b['employee_id'] or max(a['window_start'],b['window_start']) >= min(a['deadline_exclusive'],b['deadline_exclusive']), 'Overlapping employee journeys')
    return contexts


def provenance(item, scope):
    p,r,e=item; d=e.as_dict()
    return dict(contract_version=VERSION, policy=POLICY, policy_version=VERSION,
                batch_scope_sha256=scope, input_sha256=p.fingerprint,
                recommendation_sha256=r.fingerprint, evaluation_spec_sha256=e.fingerprint,
                **{k:d[k] for k in ('feature_release_id','lineage','versions','decision_cutoff','activated_at','selection_mode','decision_sha256','evaluation_sha256','rubric_content_sha256')})


def scope_digest(items):
    return digest(canonical(sorted((p.as_dict()['journey_id'],p.fingerprint) for p,_,_ in items)))


def validate_batch(items, drafts):
    """Check actual allocations, not a second call to the generator."""
    try:
        items=list(items); contexts=batch_context(items); scope=scope_digest(items)
        require(len(drafts)==len(items), 'Batch result cardinality')
        for item,c,draft in zip(items,contexts,drafts):
            d=draft.as_dict(); s=d['schedule']
            require(draft.content==canonical(d), 'Noncanonical schedule')
            require(d==dict(provenance(item,scope),schedule=s,schedule_sha256=digest(canonical(s))), 'Schedule provenance mismatch')
            _validate(c,s)
    except ScheduleError:
        raise
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as exc:
        raise ScheduleError('Invalid schedule context or draft') from exc


def _validate(c,s):
    base={k:c[k] for k in ('journey_id','employee_id','status','window_start','deadline_exclusive','partial_weeks','missing_calendar_days','calendar_complete')}
    require(all(s[k]==v for k,v in base.items()), 'Calendar or journey output mismatch')
    ev=c['evaluation']; eligible=c['status']=='OK'; mods=c['modules']; allocations=s['allocations']
    capacities={w['week_start']:w['capacity_minutes'] for w in c['weeks']}
    used=dict.fromkeys(capacities,0); counts=dict.fromkeys(capacities,0)
    required={m['module_id']:m['required_minutes'] for m in mods}; received=dict.fromkeys(required,0)
    order=list(required); last=None; completion={}; starts={}; pairs=set()
    for a in allocations:
        mid,w,n=a['module_id'],a['week_start'],a['minutes']
        require(mid in required and w in capacities and type(n) is int and n>0, 'Invalid allocation')
        require((mid,w) not in pairs, 'Duplicate module/week allocation'); pairs.add((mid,w))
        counts[w]+=1
        require(canonical(a)==canonical(dict(module_id=mid,week_start=w,minutes=n,within_week_sequence=counts[w])), 'Allocation schema or sequence')
        key=(w,counts[w]); require(last is None or key>last, 'Chronological order'); last=key
        idx=order.index(mid)
        require(all(received[x]==required[x] for x in order[:idx]), 'Serial precedence violation')
        require(all(received[p]==required[p] for p in mods[idx]['prerequisite_ids']), 'Prerequisite not fully allocated')
        require(all(used[x]==capacities[x] for x in capacities if x<w), 'Earlier capacity left idle')
        used[w]+=n; received[mid]+=n
        require(used[w]<=capacities[w] and received[mid]<=required[mid], 'Capacity or module overallocated')
        starts.setdefault(mid,w)
        if received[mid]==required[mid]: completion[mid]=w
    remaining=sum(required.values())-sum(received.values())
    require(not remaining or all(used[w]==capacities[w] for w in capacities), 'Unallocated work with usable capacity')
    expected_modules=[dict(m,allocated_minutes=received[m['module_id']],unallocated_minutes=m['required_minutes']-received[m['module_id']],first_week=starts.get(m['module_id']),completion_week=completion.get(m['module_id'])) for m in mods]
    milestones=[]
    for m in ev['module_evaluations']:
        mid=m['module_id']; milestones.append(dict(evaluation_id=m['evaluation_id'],module_id=mid,rubric_sha256=m['rubric_sha256'],assessment_duration_hours=None,scheduled_week=None,earliest_learning_completion_week=completion.get(mid),timing_status='PROVISIONAL',review_status='NOT_STARTED',prerequisite_pass_evaluation_ids=m['prerequisite_pass_evaluation_ids'],learning_progression_status=m['learning_progression_status'],conditional_planning_allowed=True,eligible_for_execution=False))
    independent=ev['independent_assessments']; unknown=ev['unknown_effort_count']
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
    expected=dict(base,allocations=allocations,modules=expected_modules,weeks=[dict(w,allocated_minutes=used[w['week_start']],unused_minutes=w['capacity_minutes']-used[w['week_start']]) for w in c['weeks']],
        module_evaluation_milestones=milestones,independent_assessments=independent,unknown_effort_count=unknown,
        assessment_duration_hours=ev['assessment_duration_hours'],required_minutes=sum(required.values()) if eligible else None,
        allocated_minutes=sum(received.values()) if eligible else None,unallocated_minutes=remaining if eligible else None,
        known_capacity_minutes=sum(capacities.values()) if eligible else None,learning_allocation_status=learning_status,
        full_feasibility=full,exceptions=exceptions,coverage_status=ev['coverage_status'],conditional_only=True,capacity_reserved=False)
    require(canonical(s)==canonical(expected), 'Schedule summary, milestone or governance mismatch')
