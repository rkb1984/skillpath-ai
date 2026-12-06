"""Read-only adapters for verified, release-pinned business services."""
import hashlib

from src.feature_store.unified import FeatureStore, StoreError
from src.features.publication import canonical
from src.governance.authorization import authorize
from src.planning.contracts import PlanningInput, PlanningInputError, validate_envelope
from src.planning.inputs import load_planning_input
from .contracts import EvidenceReference, ReadToolOutcome
from .gateway import ToolGateway
from .registry import ToolRegistry

_ENVELOPE_FIELDS = frozenset({
    "feature_release_id", "decision_cutoff", "activated_at", "selection_mode",
    "as_of", "lineage", "versions", "family", "status", "rows",
})
_PLANNING_FIELDS = _ENVELOPE_FIELDS | {
    "journey_id", "contract_version", "rubrics", "rubric_content_sha256",
}


class _InvalidResult(ValueError):
    pass


class _CutoffMismatch(ValueError):
    pass


def _require(condition):
    if not condition:
        raise _InvalidResult("Invalid authoritative result")


def _digest(content):
    return hashlib.sha256(content).hexdigest()


def _failure(request, code):
    return ReadToolOutcome(
        contract_version=request.contract_version, request_id=request.request_id,
        tool=request.tool, status="DENIED" if code == "POLICY_DENIED" else "ERROR",
        error_code=code,
    )


def _verify_envelope(value, arguments):
    _require(type(value) is dict and set(value) == _ENVELOPE_FIELDS)
    _require(value["feature_release_id"] == arguments.feature_release_id)
    _require(value["selection_mode"] == arguments.selection_mode)
    if value["decision_cutoff"] != arguments.decision_cutoff:
        raise _CutoffMismatch()
    _require(value["status"] in ("OK", "BLOCKED", "NOT_FOUND"))
    validate_envelope(value, arguments.feature_release_id, arguments.journey_id)


class BusinessReadAdapters:
    """Trusted application wiring; store configuration never comes from tool JSON."""

    def __init__(self, store=None):
        self._store = FeatureStore() if store is None else store

    def _journey(self, arguments):
        session = self._store.open(release_id=arguments.feature_release_id,
                                   backend=arguments.backend)
        _require(session.rid == arguments.feature_release_id
                 and session.backend == arguments.backend
                 and session.mode == arguments.selection_mode)
        if session.marker["decision_cutoff"] != arguments.decision_cutoff:
            raise _CutoffMismatch()
        value = session.journey(arguments.journey_id, "development planning only")
        _verify_envelope(value, arguments)
        return value["status"], _digest(canonical(value))

    def _planning(self, arguments):
        result = load_planning_input(arguments.feature_release_id, arguments.journey_id,
                                     backend=arguments.backend, store=self._store)
        _require(type(result) is PlanningInput and type(result.content) is bytes)
        value = result.as_dict()
        _require(type(value) is dict and set(value) == _PLANNING_FIELDS)
        _require(value["journey_id"] == arguments.journey_id
                 and value["contract_version"] == "1.0.0")
        _verify_envelope({k: value[k] for k in _ENVELOPE_FIELDS}, arguments)
        rubrics = value["rubrics"]
        _require(type(rubrics) is list)
        if value["status"] == "OK":
            _require(bool(rubrics) and value["rubric_content_sha256"] == _digest(canonical(rubrics)))
        else:
            _require(rubrics == [] and value["rubric_content_sha256"] is None)
        fingerprint = _digest(result.content)
        _require(canonical(value) == result.content and result.fingerprint == fingerprint)
        return value["status"], fingerprint

    def handle(self, request, context):
        # Also enforce policy on trusted Python-side direct handler invocation.
        if not authorize(request, context).allowed:
            return _failure(request, "POLICY_DENIED")
        try:
            operation = {"get_journey": self._journey,
                         "get_planning_input": self._planning}[request.tool]
            status, fingerprint = operation(request.arguments)
            return ReadToolOutcome(
                contract_version=request.contract_version, request_id=request.request_id,
                tool=request.tool, status=status,
                evidence=EvidenceReference(**request.arguments.model_dump(),
                                           artifact_sha256=fingerprint),
            )
        except _CutoffMismatch:
            return _failure(request, "CUTOFF_MISMATCH")
        except StoreError as exc:
            return _failure(request, "UNAVAILABLE_RELEASE" if exc.code == "UNAVAILABLE_RELEASE"
                            else "BUSINESS_ERROR")
        except (PlanningInputError, _InvalidResult, KeyError, TypeError, AttributeError, ValueError):
            return _failure(request, "INVALID_BUSINESS_RESULT")
        except OSError:
            return _failure(request, "BUSINESS_ERROR")


def build_business_gateway(store=None):
    """Construct the allowlisted gateway; no read occurs during construction."""
    adapters = BusinessReadAdapters(store)
    return ToolGateway(ToolRegistry({"get_journey": adapters.handle,
                                    "get_planning_input": adapters.handle}))
