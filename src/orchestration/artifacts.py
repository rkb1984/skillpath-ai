"""Protected, in-process artifact carrier for future draft persistence.

No database writes, external serialization API, or agent-facing interface.
The caller must be trusted application code; hashes are not credentials.
"""
from dataclasses import dataclass
import hashlib

from src.feature_store.unified import FeatureStore
from src.features.publication import canonical
from src.governance.authorization import authorize
from src.governance.principal import PrincipalContext, Purpose, Role
from src.planning.contracts import PlanningInput, validate_envelope
from src.planning.inputs import load_planning_input
from src.planning.recommender import Recommendation, recommend
from src.planning.evaluation import EvaluationSpec, build_evaluation
from src.planning.scheduler import ScheduleDraft, schedule_batch
from src.planning.schedule_validation import validate_batch
from src.tools.contracts import GetPlanningInputRequest
from .contracts import (WorkflowOutcome, parse_workflow_request, digest,
                        verify_workflow_outcome, workflow_fingerprint)
from .executor import WorkflowExecutor, PlanningPorts
from .service import APPROVED_PIN


class ArtifactBindingError(ValueError):
    pass


def require(ok):
    if not ok:
        raise ArtifactBindingError('Artifact binding rejected')


def authorize_draft(request, context, pin=APPROVED_PIN):
    require(type(context) is PrincipalContext)
    context.__post_init__()
    require(context.role in (Role.PLANNER, Role.MANAGER, Role.L_AND_D)
            and context.purpose is Purpose.PLANNING and not context.agent_chain)
    for a in request.inputs:
        require((a.feature_release_id, a.decision_cutoff) == pin)
        require(authorize(GetPlanningInputRequest(
            contract_version=request.contract_version, request_id=request.request_id,
            tool='get_planning_input', arguments=a), context).allowed)
    return digest(dict(principal_id=context.principal_id, role=context.role.value,
                       purpose=context.purpose.value, journey_ids=sorted(context.journey_ids),
                       tools=sorted(context.tools), agent_chain=[]))


class PinnedStore:
    """Check the actual opened session before any journey or catalog read."""
    def __init__(self, store, arguments):
        self.store, self.arguments = store, arguments
        self.opens = 0

    def open(self, *, release_id, backend):
        a = self.arguments
        require(self.opens == 0 and release_id == a.feature_release_id and backend == a.backend)
        self.opens += 1
        session = self.store.open(release_id=release_id, backend=backend)
        require((session.rid, session.backend, session.mode, session.marker['decision_cutoff']) ==
                (a.feature_release_id, a.backend, a.selection_mode, a.decision_cutoff))
        return session


_TYPES = (PlanningInput, Recommendation, EvaluationSpec, ScheduleDraft)
_ENVELOPE = ('feature_release_id', 'decision_cutoff', 'activated_at', 'selection_mode',
             'as_of', 'lineage', 'versions', 'family', 'status', 'rows')


def _bytes(artifact, cls):
    require(type(artifact) is cls and type(artifact.content) is bytes)
    raw = artifact.content
    require(canonical(artifact.as_dict()) == raw and
            hashlib.sha256(raw).hexdigest() == artifact.fingerprint)
    return raw


def _input_check(p, a):
    v = p.as_dict()
    require(set(v) == set(_ENVELOPE) | {'journey_id', 'contract_version', 'rubrics', 'rubric_content_sha256'})
    require(v['contract_version'] == '1.0.0' and v['journey_id'] == a.journey_id)
    require(all(v[k] == getattr(a, k) for k in ('feature_release_id', 'decision_cutoff', 'selection_mode')))
    validate_envelope({k:v[k] for k in _ENVELOPE}, a.feature_release_id, a.journey_id)
    require(type(v['rubrics']) is list)
    if v['status'] == 'OK':
        require(bool(v['rubrics']) and hashlib.sha256(canonical(v['rubrics'])).hexdigest() == v['rubric_content_sha256'])
    else:
        require(v['rubrics'] == [] and v['rubric_content_sha256'] is None)


@dataclass(frozen=True, slots=True)
class ValidatedBatch:
    request_sha256: str
    principal_sha256: str
    outcome: WorkflowOutcome
    rows: tuple[tuple[bytes, bytes, bytes, bytes], ...]
    binding_sha256: str


def _binding(request_hash, principal_hash, outcome, rows):
    return digest(dict(request_sha256=request_hash, principal_sha256=principal_hash,
                       outcome=outcome.model_dump(mode='json'),
                       artifacts=[[hashlib.sha256(b).hexdigest() for b in row] for row in rows]))


def verify_batch(batch, request, context, *, approved_pin=APPROVED_PIN):
    """Reconstruct exact artifacts and independently validate complete batch.

    A hash is not proof of validation; this function invokes the real validator.
    Returns artifacts only to trusted callers, never to a model.
    """
    principal_hash = authorize_draft(request, context, approved_pin)
    require(type(batch) is ValidatedBatch and batch.principal_sha256 == principal_hash)
    request_hash = workflow_fingerprint(request)
    require(batch.request_sha256 == request_hash)
    verify_workflow_outcome(request, batch.outcome)
    require(batch.outcome.status == 'CALCULATED' and type(batch.rows) is tuple)
    require(len(batch.rows) == len(request.inputs) == len(batch.outcome.results))
    items, drafts = [], []
    for a, result, row in zip(request.inputs, batch.outcome.results, batch.rows):
        require(type(row) is tuple and len(row) == 4 and all(type(b) is bytes for b in row))
        p,r,e,d = (cls(raw) for cls,raw in zip(_TYPES,row))
        require(tuple(_bytes(x,cls) for x,cls in zip((p,r,e,d),_TYPES)) == row)
        _input_check(p,a)
        require((p.fingerprint,r.fingerprint,e.fingerprint,d.fingerprint) ==
                (result.input_evidence.artifact_sha256,result.recommendation_sha256,
                 result.evaluation_sha256,result.schedule_sha256))
        require(p.as_dict()['status'] == result.status and
                d.as_dict()['schedule']['full_feasibility'] == result.feasibility)
        require(r.as_dict()['input_sha256'] == p.fingerprint and
                e.as_dict()['input_sha256'] == p.fingerprint and
                e.as_dict()['recommendation_sha256'] == r.fingerprint)
        items.append((p,r,e)); drafts.append(d)
    require(batch.binding_sha256 == _binding(request_hash,principal_hash,batch.outcome,batch.rows))
    require(validate_batch(items,drafts) is None)
    require(tuple(tuple(_bytes(x,c) for x,c in zip((*item,d),_TYPES))
                  for item,d in zip(items,drafts)) == batch.rows)
    return items,drafts


def calculate_batch(payload, context, *, store=None, approved_pin=APPROVED_PIN):
    """Produce a principal-bound carrier with the exact bytes from execution."""
    request = parse_workflow_request(payload)
    principal_hash = authorize_draft(request, context, approved_pin)
    store = FeatureStore() if store is None else store
    arguments = {a.journey_id:a for a in request.inputs}
    captured = []

    def load(rid,jid,*,backend):
        a = arguments[jid]
        pinned = PinnedStore(store,a)
        result = load_planning_input(rid,jid,backend=backend,store=pinned)
        require(pinned.opens == 1)
        _bytes(result,PlanningInput)
        _input_check(result,a)
        return result

    def validate(items,drafts):
        before = tuple(tuple(_bytes(x,c) for x,c in zip((*item,d),_TYPES))
                       for item,d in zip(items,drafts))
        require(validate_batch(items,drafts) is None)
        require(before == tuple(tuple(_bytes(x,c) for x,c in zip((*item,d),_TYPES))
                                for item,d in zip(items,drafts)))
        captured.append(before)

    outcome = WorkflowExecutor(PlanningPorts(load,recommend,build_evaluation,schedule_batch,validate)).execute(
        request.model_dump_json(),context)
    require(type(outcome) is WorkflowOutcome and outcome.status == 'CALCULATED' and len(captured) == 1)
    rows = captured[0]
    request_hash = workflow_fingerprint(request)
    batch = ValidatedBatch(request_hash,principal_hash,outcome,rows,
                           _binding(request_hash,principal_hash,outcome,rows))
    verify_batch(batch,request,context,approved_pin=approved_pin)
    return batch
