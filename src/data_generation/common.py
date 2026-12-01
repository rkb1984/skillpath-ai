
from pathlib import Path
import json

import pandas as pd


# Central project configuration
PROJECT_ROOT = Path(__file__).resolve().parents[2]

SOURCE_DIR = PROJECT_ROOT / "data" / "source"

MASTER_DIR = SOURCE_DIR / "master"
EVIDENCE_DIR = SOURCE_DIR / "evidence"
SCHEDULE_DIR = SOURCE_DIR / "schedules"
DOCUMENT_DIR = SOURCE_DIR / "documents"

DATASET_VERSION = "1.0.0"

# Fixed simulation date for reproducibility
AS_OF_DATE = "2026-12-07"

PLANNING_WEEKS = 12


def write_csv(records, filename):
    """Write structured records to a CSV file."""

    path = SOURCE_DIR / filename

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    dataframe = pd.DataFrame(records)

    dataframe.to_csv(
        path,
        index=False,
        encoding="utf-8"
    )

    print(f"[CSV] {filename}: {len(dataframe)} records")

    return path


def write_json(records, filename):
    """Write records to a JSON file."""

    path = SOURCE_DIR / filename

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with path.open("w", encoding="utf-8") as file:
        json.dump(
            records,
            file,
            indent=4,
            ensure_ascii=False,
            allow_nan=False
        )

    print(f"[JSON] {filename}")

    return path


def write_text(content, filename):
    """Write an unstructured text document."""

    path = SOURCE_DIR / filename

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    path.write_text(
        content.strip() + "\n",
        encoding="utf-8"
    )

    print(f"[TXT] {filename}")

    return path
