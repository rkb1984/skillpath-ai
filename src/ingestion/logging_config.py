
"""
SkillPath AI - Structured JSON logging.
"""

import json
import logging

from pathlib import Path

from .utils import utc_now


class JsonFormatter(logging.Formatter):

    """Convert Python log records into JSON lines."""

    def format(self, record):

        payload = {
            "timestamp": utc_now(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }

        payload.update(
            getattr(record, "context", {})
        )

        return json.dumps(
            payload,
            ensure_ascii=False,
        )


def configure_logger(log_path):

    """Configure console and JSONL file logging."""

    log_path = Path(log_path)

    log_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    logger = logging.getLogger(
        "skillpath.ingestion"
    )

    logger.setLevel(logging.INFO)

    logger.propagate = False

    # Avoid duplicate handlers on repeated initialization.
    for handler in list(logger.handlers):

        logger.removeHandler(handler)

        handler.close()

    file_handler = logging.FileHandler(
        log_path,
        encoding="utf-8",
    )

    file_handler.setFormatter(
        JsonFormatter()
    )

    console_handler = logging.StreamHandler()

    console_handler.setFormatter(
        logging.Formatter(
            "%(levelname)s | %(message)s"
        )
    )

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger
