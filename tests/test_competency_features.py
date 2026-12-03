import os
from copy import deepcopy

import pytest

from src.features.competency import estimate, build_features

CUTOFF = '2026-12-07T09:00:00+05:30'


def row(**changes):
    return dict(dict(evidence_id='E1', employee_id='EMP001', skill_id='SK001',
                     proficiency_level=2, confidence=0.8, review_status='APPROVED',
                     source_id='D1', record_version='1.0.0', effective_at=CUTOFF,
                     available_at=CUTOFF), **changes)


def calc(rows):
    return estimate('EMP001', 'SK001', rows, CUTOFF)


@pytest.mark.parametrize('changes', [dict(review_status='PENDING'), dict(proficiency_level=None),
    dict(confidence=0), dict(available_at='2026-12-07T09:00:01+05:30'),
    dict(effective_at='2026-12-08T09:00:00+05:30', available_at='2026-12-08T09:00:00+05:30'),
    dict(employee_id='EMP002'), dict(skill_id='SK002')])
def test_excluded_evidence(changes):
    assert calc([row(**changes)]).proficiency is None


def test_zero_is_observed():
    result = calc([row(proficiency_level=0)])
    assert result.proficiency == 0 and result.status == 'OBSERVED'
    assert calc([]).status == 'UNKNOWN'


def test_weighted_mean_and_freshness():
    older = row(evidence_id='E2', proficiency_level=4, confidence=0.8,
                effective_at='2026-06-10T09:00:00+05:30', available_at='2026-06-10T09:00:00+05:30')
    result = calc([older, row()])
    assert result.proficiency == pytest.approx(8/3)
    assert result.evidence_lineage[1]['freshness'] == pytest.approx(0.5)
    assert result.evidence_confidence == pytest.approx(0.8)
    assert result.freshness == pytest.approx(5/6)
    assert result == calc([row(), older])


def test_confidence_weighting():
    assert calc([row(confidence=1), row(evidence_id='E2', proficiency_level=5, confidence=0.5)]).proficiency == pytest.approx(3)


def test_future_noninterference():
    assert calc([row()]) == calc([row(), row(evidence_id='E2', proficiency_level=5, available_at='2026-12-08T09:00:00+05:30')])


def test_schedule_noninterference():
    a = row()
    b = deepcopy(a)
    b.update(learning_hours=0, shift='NIGHT', approved_leave=True)
    assert calc([a]) == calc([b])


def test_grid_and_lineage():
    result = build_features(['EMP001','EMP002'], ['SK001','SK002'], [row()], CUTOFF)
    assert len(result) == 4
    assert result[0]['evidence_ids'] == ('E1',)
    assert result[0]['evidence_lineage'][0]['source_id'] == 'D1'
    assert sum(r['status']=='UNKNOWN' for r in result) == 3


def test_invalid_chronology():
    with pytest.raises(ValueError):
        calc([row(available_at='2026-12-06T09:00:00+05:30')])


def test_release_integration():
    from src.features.cli import preview
    release = os.environ.get('STORAGE_RELEASE_ID')
    if not release:
        pytest.fail('STORAGE_RELEASE_ID is not configured')
    result = preview(release)
    assert result['summary'] == dict(rows=80, observed=15, unknown=65)
    rows = {(r['employee_id'], r['skill_id']): r for r in result['features']}
    assert rows['EMP003','SK011']['proficiency'] == 0
    assert rows['EMP001','SK016']['proficiency'] is None
    assert rows['EMP001','SK001']['evidence_ids'] == ('EV002',)
    assert all(r['status']=='UNKNOWN' for r in result['features'] if r['employee_id']=='EMP004')
    assert any(r['employee_id']=='EMP004' and r['planning_status']=='BLOCKED' for r in result['planning_status'])
    assert result['lineage']['storage_release_id'] == release
    assert result['lineage']['quality_run_id'] == os.environ['QUALITY_RUN_ID']
