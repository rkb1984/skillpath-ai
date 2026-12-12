"""Tests for feature store dashboard services."""

from unittest.mock import Mock

import pytest

from dashboard.services import (
    feature_store_service as service,
)


@pytest.fixture
def competency_record():

    return {
        "employee_id": "EMP001",
        "skill_id": "SK001",
        "status": "OBSERVED",
        "proficiency": 3.0,
        "evidence_count": 2,

        "evidence_lineage": [
            {
                "evidence_id": "EV001",
                "weight": 0.5,
                "proficiency_level": 2,
            },
            {
                "evidence_id": "EV002",
                "weight": 0.5,
                "proficiency_level": 4,
            },
        ],
    }


def test_competency_reconstruction(
    monkeypatch,
    competency_record,
):

    monkeypatch.setattr(
        service,
        "load_competency_records",
        lambda *args: [competency_record],
    )

    result = service.explain_competency(
        Mock(),
        "EMP001",
        "SK001",
    )

    assert result["calculation_matches"]

    assert (
        result["reconstructed_proficiency"]
        == pytest.approx(3.0)
    )


def test_unknown_competency(
    monkeypatch,
):

    record = {
        "employee_id": "EMP001",
        "skill_id": "SK003",
        "status": "UNKNOWN",
        "proficiency": None,
        "evidence_count": 0,
        "evidence_lineage": [],
    }

    monkeypatch.setattr(
        service,
        "load_competency_records",
        lambda *args: [record],
    )

    result = service.explain_competency(
        Mock(),
        "EMP001",
        "SK003",
    )

    assert (
        result["reconstructed_proficiency"]
        is None
    )

    assert result["calculation_matches"]


def test_invalid_unknown_competency(
    monkeypatch,
):

    record = {
        "employee_id": "EMP001",
        "skill_id": "SK003",
        "status": "UNKNOWN",
        "proficiency": 0,
        "evidence_count": 0,
        "evidence_lineage": [],
    }

    monkeypatch.setattr(
        service,
        "load_competency_records",
        lambda *args: [record],
    )

    with pytest.raises(ValueError):

        service.explain_competency(
            Mock(),
            "EMP001",
            "SK003",
        )


def test_evidence_count_mismatch(
    monkeypatch,
    competency_record,
):

    competency_record[
        "evidence_count"
    ] = 3

    monkeypatch.setattr(
        service,
        "load_competency_records",
        lambda *args: [competency_record],
    )

    with pytest.raises(ValueError):

        service.explain_competency(
            Mock(),
            "EMP001",
            "SK001",
        )


def test_proficiency_mismatch_detected(
    monkeypatch,
    competency_record,
):

    competency_record[
        "proficiency"
    ] = 5.0

    monkeypatch.setattr(
        service,
        "load_competency_records",
        lambda *args: [competency_record],
    )

    result = service.explain_competency(
        Mock(),
        "EMP001",
        "SK001",
    )

    assert not result["calculation_matches"]


def test_nonpositive_weight_rejected(
    monkeypatch,
    competency_record,
):

    for row in competency_record[
        "evidence_lineage"
    ]:

        row["weight"] = 0

    monkeypatch.setattr(
        service,
        "load_competency_records",
        lambda *args: [competency_record],
    )

    with pytest.raises(ValueError):

        service.explain_competency(
            Mock(),
            "EMP001",
            "SK001",
        )


def configure_comparison(
    monkeypatch,
    canonical,
    offline,
    online,
):

    monkeypatch.setattr(
        service,
        "load_registry",
        lambda context: {
            "competency": {
                "primary_key": [
                    "employee_id",
                    "skill_id",
                ]
            }
        },
    )

    monkeypatch.setattr(
        service,
        "load_canonical_family",
        lambda *args: [canonical],
    )

    def retrieve(
        context,
        family,
        key_values,
        backend,
    ):

        row = (
            offline
            if backend == "offline"
            else online
        )

        return {
            "rows": (
                [row]
                if row is not None
                else []
            ),
            "status": (
                "OK"
                if row is not None
                else "NOT_FOUND"
            ),
            "selection_mode": "SNAPSHOT_REPLAY",
        }

    monkeypatch.setattr(
        service,
        "retrieve_feature",
        retrieve,
    )


def test_cross_store_parity(
    monkeypatch,
    competency_record,
):

    configure_comparison(
        monkeypatch,
        competency_record,
        dict(competency_record),
        dict(competency_record),
    )

    result = service.compare_feature_record(
        Mock(),
        "competency",
        ["EMP001", "SK001"],
    )

    assert result["parity_passed"]


def test_cross_store_mismatch(
    monkeypatch,
    competency_record,
):

    altered = dict(
        competency_record
    )

    altered["proficiency"] = 4.0

    configure_comparison(
        monkeypatch,
        competency_record,
        competency_record,
        altered,
    )

    result = service.compare_feature_record(
        Mock(),
        "competency",
        ["EMP001", "SK001"],
    )

    assert not result["parity_passed"]


def test_missing_online_record(
    monkeypatch,
    competency_record,
):

    configure_comparison(
        monkeypatch,
        competency_record,
        competency_record,
        None,
    )

    result = service.compare_feature_record(
        Mock(),
        "competency",
        ["EMP001", "SK001"],
    )

    assert not result["parity_passed"]

    assert (
        result["online_status"]
        == "NOT_FOUND"
    )


def test_unknown_family_rejected(
    monkeypatch,
):

    monkeypatch.setattr(
        service,
        "load_registry",
        lambda context: {},
    )

    with pytest.raises(ValueError):

        service.retrieve_feature(
            Mock(),
            "invalid_family",
            ["EMP001"],
            backend="online",
        )