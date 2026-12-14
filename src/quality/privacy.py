
"""
SkillPath AI - Prototype free-text privacy scrubbing.

Pattern-based PII detection for synthetic test data.
Not a comprehensive production DLP solution.
"""

import re

from collections import Counter


EMAIL_PATTERN = re.compile(

    r"\b[A-Za-z0-9._%+-]+"
    r"@[A-Za-z0-9.-]+"
    r"\.[A-Za-z]{2,}\b"

)


PHONE_PATTERN = re.compile(

    r"(?<!\d)"
    r"(?:\+91[\s-]?)?"
    r"[6-9]\d{4}[\s-]?\d{5}"
    r"(?!\d)"

)


# Aadhaar: 12 digits, first one 2-9, usually written 4-4-4. We don't run
# the Verhoeff checksum - for masking, a false positive is the cheap mistake.
AADHAAR_PATTERN = re.compile(

    r"(?<!\d)"
    r"[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}"
    r"(?!\d)"

)


# PAN: 5 letters, 4 digits, 1 letter; the 4th letter is the holder type.
PAN_PATTERN = re.compile(

    r"\b[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]\b"

)


PATTERNS = {

    "EMAIL": EMAIL_PATTERN,

    "PHONE": PHONE_PATTERN,

    "AADHAAR": AADHAAR_PATTERN,

    "PAN": PAN_PATTERN,

}


# Apply PII scanning to narrative text, not IDs or dates.

FREE_TEXT_FIELDS = {

    "title",
    "text",
    "evidence_text",
    "practical_task",
    "criterion",
    "description",
    "reason_category",

}


def scrub_text(text):

    """
    Return sanitized text and redaction counts.

    Detected original PII values are not returned.
    """

    findings = Counter()

    for category, pattern in PATTERNS.items():

        text, count = pattern.subn(

            f"[REDACTED_{category}]",

            text,

        )

        if count:

            findings[category] += count

    return text, dict(findings)


def scrub_record(record):

    """
    Recursively sanitize known narrative fields.

    Preserve identifiers, timestamps and numeric values.
    """

    findings = Counter()

    def visit(value, field=None):

        if isinstance(value, dict):

            return {

                key: visit(item, key)

                for key, item in value.items()

            }

        if isinstance(value, list):

            return [

                visit(item, field)

                for item in value

            ]

        if (
            isinstance(value, str)
            and field in FREE_TEXT_FIELDS
        ):

            sanitized, counts = scrub_text(value)

            findings.update(counts)

            return sanitized

        return value

    clean = visit(record)

    return clean, dict(findings)
