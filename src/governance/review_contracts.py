"""Human review wire contracts; not agent tools or authorization tokens."""
import hashlib
import json
import re
from typing import Literal
from pydantic import field_validator, model_validator
from src.tools.contracts import (StrictContract, RequestId, JourneyId, Sha256,
    ReadRequestBase, PinnedReadArguments, MAX_REQUEST_BYTES, _unique_object,
    _reject_constant)


class ReviewContractError(ValueError):
    pass


class ReviewCommand(StrictContract):
    contract_version: Literal['1.0.0']
    request_id: RequestId
    action: Literal['SUBMIT', 'APPROVE', 'REJECT']
    journey_id: JourneyId
    revision_id: str
    expected_content_sha256: Sha256
    expected_status: Literal['DRAFT', 'PENDING_REVIEW']
    reason: str
    acknowledge_unknown: bool

    @field_validator('request_id')
    @classmethod
    def request_identifier(cls, value):
        return ReadRequestBase.check_request_id(value)

    @field_validator('journey_id')
    @classmethod
    def journey_identifier(cls, value):
        return PinnedReadArguments.check_journey_id(value)

    @field_validator('revision_id')
    @classmethod
    def revision_identifier(cls, value):
        if not re.fullmatch(r'PLAN_[0-9a-f]{32}', value):
            raise ValueError('Invalid revision identifier')
        return value

    @field_validator('expected_content_sha256')
    @classmethod
    def content_digest(cls, value):
        if not re.fullmatch(r'[0-9a-f]{64}', value):
            raise ValueError('Invalid content fingerprint')
        return value

    @field_validator('reason')
    @classmethod
    def valid_reason(cls, value):
        if not 1 <= len(value) <= 256 or value.strip() != value or not value.isprintable():
            raise ValueError('Invalid review reason')
        return value

    @model_validator(mode='after')
    def consistent_action(self):
        if self.expected_status != ('DRAFT' if self.action == 'SUBMIT' else 'PENDING_REVIEW'):
            raise ValueError('Invalid expected review status')
        if self.acknowledge_unknown and self.action != 'APPROVE':
            raise ValueError('Acknowledgement only permitted for approval')
        return self


def parse_review_command(payload):
    try:
        if type(payload) not in (str, bytes):
            raise ValueError
        raw = payload.encode('utf-8') if type(payload) is str else payload
        if not 0 < len(raw) <= MAX_REQUEST_BYTES:
            raise ValueError
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object,
                           parse_constant=_reject_constant)
        if type(value) is not dict:
            raise ValueError
        return ReviewCommand.model_validate(value, strict=True)
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise ReviewContractError('Invalid human review command') from None


def review_fingerprint(command):
    try:
        if type(command) is not ReviewCommand:
            raise ValueError
        checked = ReviewCommand.model_validate(command, strict=True)
        raw = json.dumps(checked.model_dump(mode='json'), sort_keys=True,
                         separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()
        return hashlib.sha256(raw).hexdigest()
    except (ValueError, TypeError, UnicodeError, AttributeError):
        raise ReviewContractError('Invalid human review command') from None


class ReviewReceipt(StrictContract):
    """Historical transaction receipt, never a current-state projection."""
    contract_version: Literal['1.0.0']
    request_id: RequestId
    command_sha256: Sha256
    revision_id: str
    status: Literal['PENDING_REVIEW', 'APPROVED', 'REJECTED']
    assessment_execution_authorized: Literal[False] = False

    @field_validator('assessment_execution_authorized', mode='before')
    @classmethod
    def no_execution(cls, value):
        if value is not False:
            raise ValueError('Execution prohibited')
        return value


def verify_review_receipt(command, receipt):
    try:
        fingerprint = review_fingerprint(command)
        if type(receipt) is not ReviewReceipt:
            raise ValueError
        checked = ReviewReceipt.model_validate(receipt, strict=True)
        if (checked.request_id != command.request_id or
                checked.command_sha256 != fingerprint or
                checked.revision_id != command.revision_id or
                checked.status != {'SUBMIT':'PENDING_REVIEW','APPROVE':'APPROVED','REJECT':'REJECTED'}[command.action]):
            raise ValueError
        return checked
    except (ValueError, TypeError, AttributeError, KeyError):
        raise ReviewContractError('Invalid review receipt binding') from None
