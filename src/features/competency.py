"""Deterministic competency features; no scheduling inputs."""
from dataclasses import asdict, dataclass
from datetime import datetime
from math import fsum, isfinite

FEATURE_VERSION = "1.0.0"
HALF_LIFE_DAYS = 180.0


def timestamp(value):
    result = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("Timezone-aware timestamp required")
    return result


@dataclass(frozen=True)
class CompetencyFeature:
    employee_id: str
    skill_id: str
    proficiency: float | None
    evidence_confidence: float | None
    freshness: float | None
    latest_evidence_age_days: float | None
    evidence_count: int
    evidence_ids: tuple[str, ...]
    evidence_lineage: tuple[dict, ...]
    status: str


def estimate(employee_id, skill_id, evidence, cutoff):
    """Estimate from approved, visible, numerical observations with positive weight."""
    cutoff = timestamp(cutoff)
    used = []
    seen = set()
    for row in sorted(evidence, key=lambda r: r['evidence_id']):
        if (row['employee_id'], row['skill_id']) != (employee_id, skill_id):
            continue
        if row['review_status'] != 'APPROVED' or row['proficiency_level'] is None:
            continue
        effective = timestamp(row['effective_at'])
        available = timestamp(row['available_at'])
        if available < effective:
            raise ValueError('Invalid evidence chronology')
        if effective > cutoff or available > cutoff:
            continue
        level, confidence = row['proficiency_level'], row['confidence']
        if not (isfinite(level) and 0 <= level <= 5 and isfinite(confidence) and 0 <= confidence <= 1):
            raise ValueError('Invalid evidence values')
        if row['evidence_id'] in seen:
            raise ValueError('Duplicate visible evidence identifier')
        seen.add(row['evidence_id'])
        age = (cutoff - effective).total_seconds() / 86400
        freshness = 2 ** (-age / HALF_LIFE_DAYS)
        weight = confidence * freshness
        if weight > 0:
            used.append(dict(evidence_id=row['evidence_id'], source_id=row['source_id'],
                             record_version=row['record_version'], effective_at=effective.isoformat(),
                             available_at=available.isoformat(), proficiency_level=level,
                             confidence=confidence, age_days=age, freshness=freshness, weight=weight))
    if not used:
        return CompetencyFeature(employee_id, skill_id, None, None, None, None, 0, (), (), 'UNKNOWN')
    total = fsum(r['weight'] for r in used)
    return CompetencyFeature(
        employee_id, skill_id,
        fsum(r['weight'] * r['proficiency_level'] for r in used) / total,
        fsum(r['weight'] * r['confidence'] for r in used) / total,
        fsum(r['weight'] * r['freshness'] for r in used) / total,
        min(r['age_days'] for r in used), len(used),
        tuple(r['evidence_id'] for r in used), tuple(used), 'OBSERVED')


def build_features(employee_ids, skill_ids, evidence, cutoff):
    """Dense employee-skill grid, including explicit unknowns."""
    cutoff = timestamp(cutoff)
    return [asdict(estimate(employee, skill, evidence, cutoff))
            for employee in sorted(set(employee_ids))
            for skill in sorted(set(skill_ids))]
