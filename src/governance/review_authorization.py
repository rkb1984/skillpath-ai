"""Human-channel grants; constructed only by trusted application wiring."""
from dataclasses import dataclass
from enum import Enum
from src.governance.principal import PrincipalContext, Purpose, Role
from .review_contracts import ReviewCommand, review_fingerprint, ReviewContractError

SUBMITTERS = frozenset({Role.PLANNER, Role.MANAGER, Role.L_AND_D})
REVIEWERS = frozenset({Role.MANAGER, Role.L_AND_D})
ACTIONS = frozenset({'SUBMIT', 'APPROVE', 'REJECT'})


@dataclass(frozen=True, slots=True)
class HumanReviewGrant:
    principal: PrincipalContext
    actions: frozenset[str]

    def __post_init__(self):
        p = self.principal
        if type(p) is not PrincipalContext:
            raise ValueError('Invalid human review grant')
        p.__post_init__()
        if (p.agent_chain or p.purpose is not Purpose.PLANNING
                or p.role not in SUBMITTERS):
            raise ValueError('Invalid human review grant')
        if (type(self.actions) is not frozenset or not self.actions
                or any(type(a) is not str for a in self.actions)
                or not self.actions <= ACTIONS):
            raise ValueError('Invalid review action scope')
        if p.role not in REVIEWERS and self.actions != frozenset({'SUBMIT'}):
            raise ValueError('Review role capability exceeded')


class ReviewDecision(str, Enum):
    ALLOW = 'ALLOW'
    INVALID_COMMAND = 'INVALID_COMMAND'
    INVALID_GRANT = 'INVALID_GRANT'
    ACTION_DENIED = 'ACTION_DENIED'
    SCOPE_DENIED = 'SCOPE_DENIED'
    REVISION_MISMATCH = 'REVISION_MISMATCH'
    SELF_REVIEW = 'SELF_REVIEW'

    @property
    def allowed(self):
        return self is ReviewDecision.ALLOW


def authorize_review(command, grant):
    """Pure preflight, also mandatory on replay before any database read."""
    try:
        review_fingerprint(command)
    except ReviewContractError:
        return ReviewDecision.INVALID_COMMAND
    try:
        if type(grant) is not HumanReviewGrant:
            raise ValueError
        grant.__post_init__()
    except (ValueError, TypeError, AttributeError, KeyError):
        return ReviewDecision.INVALID_GRANT
    if command.action not in grant.actions:
        return ReviewDecision.ACTION_DENIED
    if command.journey_id not in grant.principal.journey_ids:
        return ReviewDecision.SCOPE_DENIED
    return ReviewDecision.ALLOW


def authorize_revision(command, grant, row):
    """Bind to authoritative immutable revision fields inside a transaction.

    Current-state and event-currency predicates belong to the commit path,
    not historical receipt replay. Never supply a caller-controlled row.
    """
    decision = authorize_review(command, grant)
    if not decision.allowed:
        return decision
    if (type(row) is not dict or any(type(row.get(k)) is not str for k in
            ('revision_id', 'journey_id', 'content_sha256', 'creator'))
            or not row['creator'].strip()
            or row['revision_id'] != command.revision_id
            or row['journey_id'] != command.journey_id
            or row['content_sha256'] != command.expected_content_sha256):
        return ReviewDecision.REVISION_MISMATCH
    if command.action != 'SUBMIT' and row['creator'] == grant.principal.principal_id:
        return ReviewDecision.SELF_REVIEW
    return ReviewDecision.ALLOW
