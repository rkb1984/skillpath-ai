from dataclasses import FrozenInstanceError, replace
import pytest
from src.governance.principal import PrincipalContext, Purpose, Role, AgentRole
from src.governance.review_contracts import parse_review_command
from src.governance.review_authorization import (
    HumanReviewGrant, ReviewDecision as D, authorize_review, authorize_revision,
)
from test_review_contracts import payload


def principal(role=Role.MANAGER, **changes):
    fields=dict(principal_id='reviewer', role=role, purpose=Purpose.PLANNING,
                journey_ids=frozenset({'J001'}), tools=frozenset())
    fields.update(changes)
    return PrincipalContext(**fields)


def grant(actions=('SUBMIT','APPROVE','REJECT'), **changes):
    return HumanReviewGrant(principal(**changes), frozenset(actions))


def row(**changes):
    return dict(revision_id='PLAN_'+'a'*32, journey_id='J001',
                content_sha256='b'*64, creator='planner', **changes)


@pytest.mark.parametrize('role', list(Role))
@pytest.mark.parametrize('action', ['SUBMIT','APPROVE','REJECT'])
def test_role_action_matrix(role, action):
    allowed = role in (Role.MANAGER,Role.L_AND_D) or (role is Role.PLANNER and action=='SUBMIT')
    if allowed:
        g=grant((action,),role=role)
        assert authorize_review(parse_review_command(payload(action)),g) is D.ALLOW
    else:
        with pytest.raises(ValueError): grant((action,),role=role)


@pytest.mark.parametrize('purpose',[Purpose.JOURNEY_VIEW,Purpose.EXPLANATION,Purpose.DISRUPTION_ANALYSIS])
def test_wrong_purpose(purpose):
    with pytest.raises(ValueError): grant(purpose=purpose)


@pytest.mark.parametrize('agent',list(AgentRole))
def test_agent_denied(agent):
    with pytest.raises(ValueError): grant(agent_chain=(agent,))


@pytest.mark.parametrize('actions',[set(['SUBMIT']),frozenset(),frozenset({'DELETE'}),frozenset({1})])
def test_invalid_action_scope(actions):
    with pytest.raises(ValueError): HumanReviewGrant(principal(),actions)


@pytest.mark.parametrize('bad',[None,{},'MANAGER',principal()])
def test_untrusted_grant(bad):
    assert authorize_review(parse_review_command(payload()),bad) is D.INVALID_GRANT


def test_revoked_action():
    assert authorize_review(parse_review_command(payload('APPROVE')),grant(('SUBMIT',))) is D.ACTION_DENIED


def test_cross_scope():
    assert authorize_review(parse_review_command(payload(journey_id='J002')),grant()) is D.SCOPE_DENIED


def test_invalid_command():
    assert authorize_review(None,grant()) is D.INVALID_COMMAND
    c=parse_review_command(payload()).model_copy(update={'action':'DELETE'})
    assert authorize_review(c,grant()) is D.INVALID_COMMAND


def test_immutable_grant():
    g=grant()
    with pytest.raises(FrozenInstanceError): g.actions=frozenset({'SUBMIT'})


def test_forged_grant_revalidated():
    g=grant()
    object.__setattr__(g,'principal',principal(Role.PLANNER))
    assert authorize_review(parse_review_command(payload('APPROVE')),g) is D.INVALID_GRANT


@pytest.mark.parametrize('action',['APPROVE','REJECT'])
def test_self_review(action):
    assert authorize_revision(parse_review_command(payload(action)),grant(principal_id='planner'),row()) is D.SELF_REVIEW


def test_creator_submit():
    assert authorize_revision(parse_review_command(payload()),grant(('SUBMIT',),principal_id='planner',role=Role.PLANNER),row()) is D.ALLOW


@pytest.mark.parametrize('field,value',[('revision_id','PLAN_'+'c'*32),('journey_id','J002'),('content_sha256','c'*64),('creator',None),('creator','')])
def test_revision_binding(field,value):
    r=row(); r[field]=value
    assert authorize_revision(parse_review_command(payload('APPROVE')),grant(),r) is D.REVISION_MISMATCH


def test_replay_authorization_independent_of_mutable_state():
    c=parse_review_command(payload('APPROVE'))
    assert authorize_revision(c,grant(),row(status='SUPERSEDED')) is D.ALLOW
    assert authorize_revision(c,grant(('SUBMIT',)),row(status='SUPERSEDED')) is D.ACTION_DENIED
