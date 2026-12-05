"""Pure evaluation specifications; no assessment result or authorization is created."""
from dataclasses import dataclass
from datetime import date
import json
from src.features.publication import canonical, digest
from .contracts import PlanningInput
from .recommender import Recommendation, recommend

VERSION = '1.0.0'
POLICY_VERSION = '1.0.0'


class EvaluationError(ValueError):
    """Invalid evaluation context; no partial specification."""


def require(condition, message):
    if not condition:
        raise EvaluationError(message)


def nonblank(value):
    return type(value) is str and bool(value.strip())


def validate_rubric(r, cutoff, snapshot):
    require(r['status'] == 'APPROVED' and date.fromisoformat(r['effective_from']) <= cutoff,
            'Rubric not eligible')
    require(r['_lineage']['bronze_snapshot_id'] == snapshot, 'Rubric lineage mismatch')
    require(r['human_signoff_required'] is True and nonblank(r['reviewer_role'])
            and nonblank(r['practical_task']), 'Rubric governance mismatch')
    criteria = r['criteria']
    require(type(criteria) is list and bool(criteria), 'Missing criteria')
    require(all(nonblank(c['criterion']) and type(c['maximum_score']) is int
                and c['maximum_score'] > 0 for c in criteria), 'Invalid criteria')
    require(len({c['criterion'].strip().casefold() for c in criteria}) == len(criteria),
            'Duplicate criteria')
    require(sum(c['maximum_score'] for c in criteria) == 100, 'Invalid score total')
    require(type(r['pass_threshold']) is int and 1 <= r['pass_threshold'] <= 100,
            'Invalid threshold')


@dataclass(frozen=True)
class EvaluationSpec:
    content: bytes

    @property
    def fingerprint(self):
        return digest(self.content)

    def as_dict(self):
        return json.loads(self.content)


def build_evaluation(planning_input: PlanningInput, recommendation: Recommendation) -> EvaluationSpec:
    """Bind exact approved rubrics to a reproducible recommendation from this input."""
    try:
        return _build(planning_input, recommendation)
    except EvaluationError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise EvaluationError('Invalid evaluation context') from exc


def _build(planning_input, recommendation):
    require(isinstance(planning_input, PlanningInput) and type(planning_input.content) is bytes,
            'PlanningInput bytes required')
    require(isinstance(recommendation, Recommendation) and type(recommendation.content) is bytes,
            'Recommendation bytes required')
    # Recompute the existing pure decision, not a new recommendation policy.
    # A coherent but forged digest alone cannot establish a valid decision.
    require(recommend(planning_input).content == recommendation.content,
            'Recommendation does not match planning input')
    p, r = planning_input.as_dict(), recommendation.as_dict()
    decision = r['decision']
    status = decision['status']
    checkpoints, assessments = [], []
    if status == 'OK':
        cutoff = date.fromisoformat(p['decision_cutoff'][:10])
        snapshot = p['lineage']['bronze_snapshot_id']
        rubrics = {}
        for rubric in p['rubrics']:
            key = tuple(rubric[k] for k in ('module_id','rubric_id','rubric_version'))
            require(key not in rubrics, 'Duplicate rubric identity')
            validate_rubric(rubric, cutoff, snapshot)
            rubrics[key] = rubric
        selected = decision['selected_modules']
        for m in selected:
            mid = m['module_id']
            key = tuple(m[k] for k in ('module_id','rubric_id','rubric_version'))
            require(key in rubrics, 'Missing exact approved rubric')
            rubric = rubrics[key]
            checkpoints.append(dict(
                evaluation_id='MODULE:'+mid, module_id=mid, module_version=m['module_version'],
                sequence=m['sequence'], rubric=rubric, rubric_sha256=digest(canonical(rubric)),
                assessment_duration_hours=None, timing_status='PROVISIONAL',
                review_status='NOT_STARTED', score=None, signoff=None,
                reviewer_assignment_status='UNASSIGNED',
                learning_progression_status=('AWAITING_PREREQUISITE_SIGNOFF'
                    if m['direct_prerequisite_ids'] else 'NO_PREREQUISITE_GATE'),
                conditional_planning_allowed=True,
                eligible_for_execution=False, requires_learning_completion=True,
                prerequisite_pass_evaluation_ids=['MODULE:'+x for x in m['direct_prerequisite_ids']],
                gate_policy='HUMAN_SIGNED_PASS_REQUIRED',
                covered_skill_ids=m['covered_skill_ids']))
        for a in decision['assessment_requests']:
            # Module rubrics evaluate post-training work; do not silently repurpose them.
            incidental = sorted(m['module_id'] for m in selected if m['module_id'] in a['candidate_module_ids'])
            assessments.append(dict(
                evaluation_id='SKILL:'+a['skill_id'], requirement=a,
                assessment_duration_hours=None, timing_status='PROVISIONAL',
                review_status='DESIGN_REQUIRED', score=None, signoff=None,
                rubric=None, reviewer_role=None, human_signoff_required=True,
                reviewer_assignment_status='UNASSIGNED', conditional_planning_allowed=False,
                eligible_for_execution=False, incidental_selected_module_ids=incidental,
                design_reason='NO_APPROVED_INDEPENDENT_ASSESSMENT_SPEC'))
    count = len(checkpoints) + len(assessments)
    spec = dict(journey_id=decision['journey_id'], employee_id=decision['employee_id'], status=status,
                policy_version=POLICY_VERSION, module_evaluations=checkpoints,
                independent_assessments=assessments, learning_hours=decision['learning_hours'],
                assessment_duration_hours=None if count or status != 'OK' else 0,
                unknown_effort_count=count,
                duration_policy='UNKNOWN_UNTIL_APPROVED',
                prerequisite_policy='CONDITIONAL_PLAN_HUMAN_SIGNED_PASS_TO_PROGRESS',
                schedule_feasibility='NOT_EVALUATED',
                timing_status='PROVISIONAL' if count else 'NOT_APPLICABLE',
                coverage_status=decision['coverage_status'])
    context = {k:r[k] for k in ('feature_release_id','lineage','versions','decision_cutoff',
                                'activated_at','selection_mode','input_sha256','rubric_content_sha256','decision_sha256')}
    return EvaluationSpec(canonical(dict(context, contract_version=VERSION,
        recommendation_sha256=recommendation.fingerprint, evaluation_sha256=digest(canonical(spec)), evaluation=spec)))
