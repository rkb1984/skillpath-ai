"""Adversarial checks of the compute-only workflow's independent validation boundary."""
from dataclasses import replace
import hashlib

import pytest

from src.orchestration.contracts import STAGES, parse_workflow_request, verify_workflow_outcome
from src.orchestration.executor import WorkflowExecutor
from test_workflow_executor import artifact, fixture_ports, grant, payload


def assert_failed(result, stage, code):
    assert result.status == 'ERROR'
    assert result.failed_stage == stage
    assert result.completed_stages == STAGES[:STAGES.index(stage)]
    assert result.error_code == code
    assert result.results == ()
    assert result.validation_binding_sha256 is None
    assert result.persisted is False and result.execution_authorized is False


@pytest.mark.parametrize('target', ['input', 'recommendation', 'evaluation', 'schedule'])
def test_validator_cannot_mutate_artifact(target):
    ports, calls = fixture_ports()
    def validate(items, drafts):
        calls.append('VALIDATION')
        p, r, e = items[0]
        victim = {'input': p, 'recommendation': r, 'evaluation': e, 'schedule': drafts[0]}[target]
        changed = victim.as_dict()
        changed['tampered'] = True
        object.__setattr__(victim, 'content', artifact(changed).content)
    result = WorkflowExecutor(replace(ports, validate=validate)).execute(payload(), grant())
    assert_failed(result, 'VALIDATION', 'INVALID_RESULT')
    assert calls == list(STAGES)


@pytest.mark.parametrize('target', ['items', 'drafts'])
def test_validator_cannot_remove_batch_members(target):
    ports, calls = fixture_ports()
    def validate(items, drafts):
        calls.append('VALIDATION')
        (items if target == 'items' else drafts).pop()
    result = WorkflowExecutor(replace(ports, validate=validate)).execute(payload(('J001','J002')), grant())
    assert_failed(result, 'VALIDATION', 'INVALID_RESULT')


@pytest.mark.parametrize('stage,port', [('INPUT','load'), ('RECOMMENDATION','recommend'), ('EVALUATION','evaluate')])
def test_second_journey_failure_prevents_later_stages(stage, port):
    ports, calls = fixture_ports()
    original = getattr(ports, port)
    count = 0
    def fail_second(*args, **kwargs):
        nonlocal count
        count += 1
        result = original(*args, **kwargs)
        if count == 2:
            raise RuntimeError('PRIVATE_FAILURE_MARKER')
        return result
    result = WorkflowExecutor(replace(ports, **{port: fail_second})).execute(payload(('J001','J002')), grant())
    assert_failed(result, stage, 'STAGE_FAILED')
    assert calls == [s for s in STAGES[:STAGES.index(stage)+1] for _ in range(2)]
    assert 'PRIVATE_FAILURE_MARKER' not in result.model_dump_json()


@pytest.mark.parametrize('stage,port', [('INPUT','load'), ('RECOMMENDATION','recommend'), ('EVALUATION','evaluate'), ('SCHEDULE','schedule')])
def test_fingerprint_mismatch(stage, port):
    ports, calls = fixture_ports()
    original = getattr(ports, port)
    class Forged:
        def __init__(self, value):
            self.content = value.content
            self.fingerprint = '0'*64
        def as_dict(self):
            raise AssertionError('Digest must be checked first')
    def forge(*args, **kwargs):
        result = original(*args, **kwargs)
        return [Forged(x) for x in result] if port == 'schedule' else Forged(result)
    result = WorkflowExecutor(replace(ports, **{port: forge})).execute(payload(), grant())
    assert_failed(result, stage, 'INVALID_RESULT')
    assert calls == list(STAGES[:STAGES.index(stage)+1])


def test_validator_rejection_after_successful_scheduler():
    ports, calls = fixture_ports()
    def reject(items, drafts):
        calls.append('VALIDATION')
        raise ValueError('PRIVATE_VALIDATOR_DETAILS')
    result = WorkflowExecutor(replace(ports, validate=reject)).execute(payload(), grant())
    assert_failed(result, 'VALIDATION', 'STAGE_FAILED')
    assert calls == list(STAGES)
    assert 'PRIVATE_VALIDATOR_DETAILS' not in result.model_dump_json()


def test_binding_changes_with_request_identity():
    ports, _ = fixture_ports()
    executor = WorkflowExecutor(ports)
    first = payload()
    second = first.replace('workflow-1', 'workflow-2')
    a, b = executor.execute(first, grant()), executor.execute(second, grant())
    assert a.status == b.status == 'CALCULATED'
    assert a.results == b.results
    assert a.request_sha256 != b.request_sha256
    assert a.validation_binding_sha256 != b.validation_binding_sha256
    verify_workflow_outcome(parse_workflow_request(first), a)
    verify_workflow_outcome(parse_workflow_request(second), b)


def test_unauthorized_batch_has_no_partial_calculation():
    ports, calls = fixture_ports()
    result = WorkflowExecutor(ports).execute(payload(('J001','J002')), grant(scope=('J001',)))
    assert result.status == 'DENIED' and result.results == ()
    assert result.completed_stages == () and result.validation_binding_sha256 is None
    assert result.persisted is False and result.execution_authorized is False
    assert calls == []
