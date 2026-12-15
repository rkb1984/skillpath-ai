import csv
import json

from src.data_generation import stress_data


def write_catalog(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_stress_dataset_is_linked_and_reproducible(tmp_path, monkeypatch):
    master_dir = tmp_path / "master"
    master_dir.mkdir()
    write_catalog(master_dir / "skills.csv", [
        {"skill_id": "SK001", "skill_name": "Python"},
        {"skill_id": "SK002", "skill_name": "SQL"},
    ])
    write_catalog(master_dir / "roles.csv", [
        {"role_id": "ROLE_A"},
        {"role_id": "ROLE_B"},
    ])
    monkeypatch.setattr(stress_data, "MASTER_DIR", master_dir)

    first = tmp_path / "first"
    second = tmp_path / "second"
    manifest = stress_data.generate_stress_dataset(12, 31, first)
    stress_data.generate_stress_dataset(12, 31, second)

    assert manifest["record_counts"]["employees"] == 12
    assert manifest["record_counts"]["availability"] == 12 * stress_data.PLANNING_WEEKS
    assert manifest["journey_type_counts"] == {
        "ONBOARDING": 4,
        "PROMOTION": 4,
        "POC": 4,
    }
    assert sorted(path.name for path in first.iterdir()) == sorted(
        path.name for path in second.iterdir()
    )
    for path in first.iterdir():
        assert path.read_bytes() == (second / path.name).read_bytes()

    docs = {row["source_id"]: row for row in json.loads(
        (first / "source_documents.json").read_text(encoding="utf-8")
    )}
    evidence = json.loads((first / "skill_evidence.json").read_text(encoding="utf-8"))
    assert all(row["employee_id"] == docs[row["source_id"]]["employee_id"] for row in evidence)
    assert all(row["source_type"] == docs[row["source_id"]]["source_type"] for row in evidence)


def test_stress_dataset_rejects_too_few_employees():
    try:
        stress_data.generate_stress_dataset(employee_count=2)
    except ValueError as error:
        assert "at least 3" in str(error)
    else:
        raise AssertionError("Expected a minimum employee-count validation")