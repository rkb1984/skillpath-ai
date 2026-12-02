
"""
SkillPath AI - Shared ingestion utilities.
"""

import hashlib
import json
import time

from datetime import datetime, timezone
from pathlib import Path


def utc_now():

    """Return the current UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(content):

    """Calculate the SHA-256 hash of binary content."""

    return hashlib.sha256(content).hexdigest()


def canonical_json_bytes(value):

    """Serialize JSON consistently for content hashing."""

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def write_json(path, value):

    """Write formatted metadata to a JSON file."""

    path = Path(path)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(
            value,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        ) + "\n",
        encoding="utf-8",
    )


def safe_path(root, relative_path):

    """
    Resolve a relative path while preventing access
    outside the authorized root directory.
    """

    root = Path(root).resolve()

    relative = Path(relative_path)

    if relative.is_absolute():
        raise ValueError(
            f"Absolute path not permitted: {relative_path}"
        )

    if ".." in relative.parts:
        raise ValueError(
            f"Parent traversal not permitted: {relative_path}"
        )

    path = (root / relative).resolve()

    if not path.is_relative_to(root):
        raise ValueError(
            f"Path escapes authorized root: {relative_path}"
        )

    return path


def read_source_bytes(
    path,
    maximum_size,
    attempts=3,
    delay=0.2,
):

    """
    Read a source file as bytes with bounded retries
    for transient operating-system errors.
    """

    if attempts < 1:
        raise ValueError("At least one read attempt required")

    if maximum_size < 1:
        raise ValueError("Maximum size must be positive")

    for attempt in range(1, attempts + 1):

        try:

            with path.open("rb") as file:

                content = file.read(maximum_size + 1)

            if len(content) > maximum_size:

                raise ValueError(
                    f"File exceeds size limit: {path.name}"
                )

            return content

        except (FileNotFoundError, PermissionError):
            # Persistent configuration/access failures.
            raise

        except OSError:

            if attempt == attempts:
                raise

            time.sleep(delay * attempt)
