"""Sequential, compute-only orchestration; dependencies are trusted application code."""
from dataclasses import dataclass
import hashlib
import json
from typing import Callable, Literal

from src.governance.authorization import authorize
from src.governance.principal import PrincipalContext, Purpose
from src.tools.contracts import EvidenceReference, GetPlanningInputRequest
from .contracts import (
    STAGES, JourneyCalculation, WorkflowOutcome, WorkflowContractError,
    parse_workflow_request, validation_binding, verify_workflow_outcome,
    workflow_fingerprint,
)


@dataclass(frozen=True, slots=True)
class InvalidWorkflowRequest:
    status: Literal['ERROR'] = 'ERROR'
    error_code: Literal['INVALID_REQUEST'] = 'INVALID_REQUEST'


@dataclass(frozen=True, slots=True)
class PlanningPorts:
    load: Callable
    recommend: Callable
    evaluate: Callable
    schedule: Callable
    validate: Callable


def business_ports():
    from src.planning.inputs import load_planning_input
    from src.planning.recommender import recommend
    from src.planning.evaluation import build_evaluation
    from src.planning.scheduler import schedule_batch
    from src.planning.schedule_validation import validate_batch
    return PlanningPorts(load_planning_input, recommend, build_evaluation,
                         schedule_batch, validate_batch)


class InvalidResult(ValueError):
    pass


def _require(ok):
    if not ok:
        raise InvalidResult('Invalid business result')


def _snapshot(artifact):
    content = artifact.content
    _require(type(content) is bytes)
    fingerprint = hashlib.sha256(content).hexdigest()
    _require(artifact.fingerprint == fingerprint)
    value = json.loads(content)
    _require(type(value) is dict and value == artifact.as_dict())
    return value, fingerprint


class WorkflowExecutor:
    def __init__(self, ports=None):
        self._ports = business_ports() if ports is None else ports
        if type(self._ports) is not PlanningPorts:
            raise TypeError('Expected trusted planning ports')

    def execute(self, payload, context):
        try:
            request = parse_workflow_request(payload)
        except WorkflowContractError:
            return InvalidWorkflowRequest()
        base = dict(contract_version=request.contract_version,
                    request_id=request.request_id,
                    request_sha256=workflow_fingerprint(request))
        completed = ()

        def failure(code):
            return WorkflowOutcome(**base, status='ERROR', completed_stages=completed,
                                   failed_stage=STAGES[len(completed)], error_code=code)

        try:
            allowed = (type(context) is PrincipalContext
                       and context.purpose is Purpose.PLANNING
                       and not context.agent_chain
                       and all(authorize(GetPlanningInputRequest(
                           contract_version=request.contract_version,
                           request_id=request.request_id, tool='get_planning_input',
                           arguments=a), context).allowed for a in request.inputs))
        except Exception:
            return failure('INTERNAL_ERROR')
        if not allowed:
            return WorkflowOutcome(**base, status='DENIED', error_code='POLICY_DENIED')

        try:
            inputs = tuple(self._ports.load(a.feature_release_id, a.journey_id,
                                            backend=a.backend) for a in request.inputs)
            original = tuple(_snapshot(p) for p in inputs)
            for a, (v, _) in zip(request.inputs, original):
                _require(all(v[k] == getattr(a, k) for k in (
                    'journey_id', 'feature_release_id', 'decision_cutoff', 'selection_mode')))
                _require(v['status'] in ('OK', 'BLOCKED', 'NOT_FOUND'))
            completed += ('INPUT',)
            recommendations = tuple(self._ports.recommend(p) for p in inputs)
            recs = tuple(_snapshot(r) for r in recommendations)
            for (v, h), (r, _) in zip(original, recs):
                _require(r['input_sha256'] == h and r['decision']['status'] == v['status'])
            completed += ('RECOMMENDATION',)
            evaluations = tuple(self._ports.evaluate(p, r) for p, r in zip(inputs, recommendations))
            evs = tuple(_snapshot(e) for e in evaluations)
            for (v, _), (e, _) in zip(original, evs):
                _require(e['evaluation']['status'] == v['status'])
            completed += ('EVALUATION',)
            items = list(zip(inputs, recommendations, evaluations))
            drafts = list(self._ports.schedule(items))
            _require(len(drafts) == len(items))
            schedules = tuple(_snapshot(d) for d in drafts)
            completed += ('SCHEDULE',)
            # The inherited validator raises on invalid schedules. Never substitute
            # generator success or a digest for independent validation.
            verdict = self._ports.validate(items, drafts)
            _require(verdict is not False)
            _require(tuple(_snapshot(p) for p in inputs) == original)
            _require(tuple(_snapshot(r) for r in recommendations) == recs)
            _require(tuple(_snapshot(e) for e in evaluations) == evs)
            _require(tuple(_snapshot(d) for d in drafts) == schedules)
            _require(items == list(zip(inputs, recommendations, evaluations)))
            results = tuple(JourneyCalculation(
                input_evidence=EvidenceReference(**a.model_dump(), artifact_sha256=ih),
                status=v['status'], recommendation_sha256=rh, evaluation_sha256=eh,
                schedule_sha256=sh, feasibility=s['schedule']['full_feasibility'],
            ) for a, (v, ih), (_, rh), (_, eh), (s, sh) in zip(
                request.inputs, original, recs, evs, schedules))
            outcome = WorkflowOutcome(**base, status='CALCULATED', completed_stages=STAGES,
                                      results=results, validation_binding_sha256=
                                      validation_binding(base['request_sha256'], results))
            verify_workflow_outcome(request, outcome)
            return outcome
        except (InvalidResult, KeyError, TypeError, AttributeError):
            return failure('INVALID_RESULT')
        except Exception:
            return failure('STAGE_FAILED')
