"""Authorized durable compute service. No business writes or agent execution."""
from src.governance.authorization import authorize
from src.governance.principal import PrincipalContext, Purpose
from src.tools.contracts import GetPlanningInputRequest
from .contracts import (parse_workflow_request, WorkflowContractError,
                        WorkflowOutcome, workflow_fingerprint)
from .executor import WorkflowExecutor, InvalidWorkflowRequest
from .repository import WorkflowRepository, WorkflowRepositoryError
from .state import RunIdentity, RunState

APPROVED_PIN = ('FEAT_698ac7f04f6d5f3d8c79f2cdd737194a2aa9490daef23fcb0c2a2c38acf1d05d',
                '2026-12-07T09:00:00+05:30')


class WorkflowInProgress(WorkflowRepositoryError):
    """Existing claim; never automatically rerun an interrupted calculation."""


class DurableWorkflowService:
    def __init__(self, repository, executor=None, *, approved_pin=APPROVED_PIN):
        if type(repository) is not WorkflowRepository:
            raise TypeError('Expected trusted repository')
        self._repo = repository
        self._executor = WorkflowExecutor() if executor is None else executor
        if type(self._executor) is not WorkflowExecutor:
            raise TypeError('Expected trusted executor')
        self._pin = tuple(approved_pin)

    def execute(self, payload, context):
        try:
            request = parse_workflow_request(payload)
        except WorkflowContractError:
            return InvalidWorkflowRequest()
        try:
            allowed = (type(context) is PrincipalContext and context.purpose is Purpose.PLANNING
                       and not context.agent_chain and all(
                (a.feature_release_id, a.decision_cutoff) == self._pin and
                authorize(GetPlanningInputRequest(contract_version=request.contract_version,
                    request_id=request.request_id, tool='get_planning_input', arguments=a), context).allowed
                for a in request.inputs))
        except Exception:
            allowed = False
        if not allowed:
            return WorkflowOutcome(contract_version=request.contract_version,
                request_id=request.request_id, request_sha256=workflow_fingerprint(request),
                status='DENIED', error_code='POLICY_DENIED')
        identity = RunIdentity(principal_id=context.principal_id, request_id=request.request_id,
                               operation=request.operation, intent='COMPUTE_ONLY')
        snapshot = self._repo.register_or_replay(identity, request).snapshot
        key = identity.key
        if snapshot.state is RunState.REGISTERED:
            try:
                claim = self._repo.transition(key, expected_version=snapshot.version, target=RunState.RUNNING)
            except WorkflowRepositoryError as exc:
                if str(exc) != 'Stale workflow version':
                    raise
                snapshot = self._repo.get(key)
            else:
                outcome = self._executor.execute(request.model_dump_json(), context)
                return self._repo.finish_compute(key, expected_version=claim.version, outcome=outcome)
        if snapshot.state in (RunState.COMPLETED, RunState.FAILED, RunState.DENIED):
            return self._repo.get_outcome(key)
        raise WorkflowInProgress('Workflow already claimed; reconciliation required')
