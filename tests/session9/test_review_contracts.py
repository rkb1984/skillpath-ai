import json
import pytest
from src.governance.review_contracts import (ReviewCommand, ReviewReceipt,
    ReviewContractError, parse_review_command, review_fingerprint, verify_review_receipt)


def payload(action='SUBMIT', **changes):
    value = dict(contract_version='1.0.0', request_id='review-1', action=action,
        journey_id='J001', revision_id='PLAN_'+'a'*32, expected_content_sha256='b'*64,
        expected_status='DRAFT' if action=='SUBMIT' else 'PENDING_REVIEW',
        reason='Reviewed development plan', acknowledge_unknown=False)
    value.update(changes)
    return json.dumps(value)


@pytest.mark.parametrize('action,status', [('SUBMIT','PENDING_REVIEW'),('APPROVE','APPROVED'),('REJECT','REJECTED')])
def test_roundtrip(action,status):
    c=parse_review_command(payload(action)); r=ReviewReceipt(contract_version='1.0.0',request_id=c.request_id,
        command_sha256=review_fingerprint(c),revision_id=c.revision_id,status=status)
    assert verify_review_receipt(c,r)==r
    assert r.assessment_execution_authorized is False


@pytest.mark.parametrize('field,value', [('actor','planner'),('role','MANAGER'),('principal_id','reviewer'),
    ('agent_chain',[]),('purpose','PLANNING'),('path','/tmp/db'),('action','DELETE'),('contract_version','2.0.0'),
    ('revision_id','PLAN_bad'),('expected_content_sha256','a'*63),('journey_id','../J001'),('request_id','x\n'),
    ('reason',' '),('reason','x'*257),('reason','a\nb'),('acknowledge_unknown',1),('acknowledge_unknown',True),
    ('expected_status','PENDING_REVIEW')])
def test_invalid_fields(field,value):
    with pytest.raises(ReviewContractError): parse_review_command(payload(**{field:value}))


@pytest.mark.parametrize('raw',[None,b'\xff','{}','[]','null','{"x":1,"x":2}','{"x":NaN}','x'*8193,'\ud800'])
def test_invalid_wire(raw):
    with pytest.raises(ReviewContractError,match='Invalid human review command'): parse_review_command(raw)


def test_fingerprint_and_acknowledgement():
    c=parse_review_command(payload('APPROVE',acknowledge_unknown=True))
    assert review_fingerprint(c)==review_fingerprint(parse_review_command(json.dumps(json.loads(payload('APPROVE',acknowledge_unknown=True)),sort_keys=True)))
    assert review_fingerprint(c)!=review_fingerprint(parse_review_command(payload('APPROVE')))


def test_constructed_invalid_command():
    c=parse_review_command(payload()).model_copy(update={'acknowledge_unknown':1})
    with pytest.raises(ReviewContractError): review_fingerprint(c)


@pytest.mark.parametrize('changes',[{'request_id':'other'},{'revision_id':'PLAN_'+'c'*32}, {'command_sha256':'d'*64},{'status':'APPROVED'},{'assessment_execution_authorized':True},{'assessment_execution_authorized':0}])
def test_receipt_binding(changes):
    c=parse_review_command(payload()); r=ReviewReceipt(contract_version='1.0.0',request_id=c.request_id,
        command_sha256=review_fingerprint(c),revision_id=c.revision_id,status='PENDING_REVIEW')
    with pytest.raises(ReviewContractError): verify_review_receipt(c,r.model_copy(update=changes))
