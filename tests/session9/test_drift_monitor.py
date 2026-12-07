"""Record-level feature drift regression tests."""

from copy import deepcopy

import pytest

from src.features.publication import registry
from src.orchestration.drift_monitor import (
    compare_family,
    compare_releases,
)


FAMILY = "actions"


def row(identifier="A001", value=10):
    result = {
        key: identifier
        for key in registry()[FAMILY]["primary_key"]
    }
    result["planning_days"] = value
    return result


def test_identical_records():
    rows = [row()]
    result = compare_family(FAMILY, rows, rows)

    assert result["drift_detected"] is False
    assert result["affected_records"] == 0
    assert result["unchanged_records"] == 1


def test_added_record():
    result = compare_family(
        FAMILY, [row()], [row(), row("A002")]
    )

    assert result["added_records"] == 1
    assert result["affected_record_pct"] == 50
    assert result["drift_detected"] is True


def test_removed_record():
    result = compare_family(
        FAMILY, [row(), row("A002")], [row()]
    )

    assert result["removed_records"] == 1
    assert result["affected_record_pct"] == 50


def test_changed_value():
    result = compare_family(
        FAMILY, [row(value=10)], [row(value=15)]
    )

    assert result["changed_records"] == 1
    assert result["changed_fields"] == {"planning_days": 1}
    assert result["affected_record_pct"] == 100


def test_record_order_independence():
    rows = [row(), row("A002")]

    result = compare_family(
        FAMILY, rows, list(reversed(rows))
    )

    assert result["drift_detected"] is False


def test_duplicate_business_key():
    with pytest.raises(ValueError, match="Duplicate"):
        compare_family(
            FAMILY, [row()], [row(), row()]
        )


def test_empty_family():
    result = compare_family(FAMILY, [], [])

    assert result["affected_records"] == 0
    assert result["affected_record_pct"] == 0
    assert result["drift_detected"] is False


def test_missing_feature_family():
    baseline = {name: [] for name in registry()}
    candidate = deepcopy(baseline)
    candidate.pop(FAMILY)

    with pytest.raises(ValueError, match="inventory"):
        compare_releases(baseline, candidate)


def test_release_level_aggregation():
    baseline = {name: [] for name in registry()}
    baseline[FAMILY] = [row()]

    candidate = deepcopy(baseline)
    candidate[FAMILY][0]["planning_days"] = 20

    result = compare_releases(baseline, candidate)

    assert result["families_compared"] == len(registry())
    assert result["affected_records"] == 1
    assert result["drifted_families"] == [FAMILY]
    assert result["drift_detected"] is True
    assert baseline[FAMILY][0]["planning_days"] == 10
