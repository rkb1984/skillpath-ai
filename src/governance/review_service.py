"""Trusted human review entry point."""

from src.features.publication import canonical, digest
from src.planning.repository import PlanRepository, RepositoryError
from .review_contracts import (
    parse_review_command,
    review_fingerprint,
    ReviewReceipt,
    verify_review_receipt,
)
from .review_authorization import (
    authorize_review,
    authorize_revision,
)


class ReviewService:
    def __init__(self, repository):
        if type(repository) is not PlanRepository:
            raise TypeError("Trusted plan repository required")
        self.repository = repository

    def execute(self, payload, grant):
        command = parse_review_command(payload)

        if not authorize_review(command, grant).allowed:
            raise RepositoryError("Human review denied")

        principal = grant.principal
        fingerprint = review_fingerprint(command)

        request_id = "S9_REVIEW_" + digest(canonical({
            "principal_id": principal.principal_id,
            "request_id": command.request_id,
        }))

        def guard(row, replay_check):
            if not authorize_revision(
                command, grant, row
            ).allowed:
                raise RepositoryError("Human review denied")

            if not replay_check:
                if row["status"] != command.expected_status:
                    raise RepositoryError(
                        "Stale expected review status"
                    )

        result = self.repository.transition(
            command.revision_id,
            action=command.action,
            request_id=request_id,
            actor=principal.principal_id,
            role=principal.role.value,
            reason=command.reason,
            acknowledge_unknown=command.acknowledge_unknown,
            _review_guard=guard,
            _command_sha256=fingerprint,
        )

        receipt = ReviewReceipt(
            contract_version="1.0.0",
            request_id=command.request_id,
            command_sha256=fingerprint,
            revision_id=result["revision_id"],
            status=result["status"],
        )

        return verify_review_receipt(command, receipt)
