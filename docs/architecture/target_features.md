# Target competency features — checkpoint 6.3

Target feature contract 1.0.0 consumes the existing competency feature contract
1.0.0 from the same corrected quality 1.0.1 storage release. Run
`python -m src.features.target_cli --release-id "$STORAGE_RELEASE_ID"`.
The JSON preview does not publish a persistent feature store or modify storage.

## Grain and inputs

Skill features: journey_id × employee_id × skill_id × release decision context.
Journey summaries: journey_id × employee_id × release decision context.
The envelope records Bronze, Silver, storage and feature versions, cutoff,
Silver content fingerprint and competency half-life. The input adapter reads
selected_jds, employee_journeys, role_skills, job_descriptions, skills and
additional_requirements using fully consumed, read-only DuckDB queries. It
reuses src.features.cli.preview for competencies and planning eligibility.
The selected JD is matched by role and version; matrix effective date and JD
effective date must be at or before the cutoff's local calendar date. JD
availability must also be at or before the cutoff. This explicit filtering
addresses a limitation of the Session 5 journey_target_skills view; the
view itself is unchanged. The validated release is trusted as immutable.

## Rules and feature dictionary

| Feature | Definition |
|---|---|
| formal_target | Selected formal JD target, or null for new additional skills |
| target_level | Maximum of formal and visible approved additional targets |
| importance_weight | Formal matrix weight, or default 1 for a new additional skill |
| proficiency | Checkpoint 6.2 estimate; null is unknown, 0 is observed zero |
| gap | max(0, target - proficiency), null if proficiency is unknown |
| attainment | min(1, proficiency / target), null for unknown or zero target |
| weighted_shortfall | importance_weight × (1 - attainment), null if attainment is null |
| status | ASSESSMENT_REQUIRED, DEVELOPMENT_GAP, MEETS_TARGET, ABOVE_TARGET or NO_POSITIVE_TARGET |
| evidence_confidence, freshness | Unchanged competency diagnostics |
| evidence_ids, evidence_lineage | Original contributing observations and versions |
| formal_lineage | Target role, journey type, JD version/ID/availability, matrix effective date |
| additional_lineage | All visible approved contributing requirement IDs, sources, versions, levels and timestamps |
| pending_requirements | Visible pending requirements, reported separately; no change to target or score |
| blocked_journeys | Non-ready journey controls; no target or summary rows |

Additional requirements must match journey employee identity, have valid
chronology (effective <= available <= cutoff), and be approved to modify targets.
Duplicate formal keys, visible requirement IDs, competency keys, and eligibility
keys fail closed. Every ready journey must have a selected formal target set.
No approval is performed by this module. The overlap policy is maximum target,
not addition; formal weights are not increased by duplicate demand.

Positive targets alone participate in journey aggregate calculations. Total weight
W includes unknown requirements. Observed weight K includes only known proficiency.
Coverage = K/W. Lower bound = sum(weight × attainment for known targets)/W.
Upper bound = lower + (1 - coverage), capped at 1. Complete-evidence attainment
is null unless coverage is 100%. If W = 0, coverage and bounds are null.
Bounds describe unknown evidence, not calibrated statistical uncertainty or
employment suitability. Above-target skills cannot compensate for other gaps.
Strength count includes MEETS_TARGET and ABOVE_TARGET; gap count includes only
known positive gaps. Unknown skills require assessment rather than an imputed gap.

## Governance and verification

The transform has no schedule inputs. The existing journey eligibility gate may
block plan generation (including missing schedule feeds); it does not alter
attainment arithmetic. A blocked journey produces no target features or score.
This is learning-development support only, not employee ranking, automatic
promotion, probation or assignment approval. Pending requirements remain pending.
The default weight of 1 and maximum-target policy require SME validation.
Approval timestamps/history, complete historical replay, source independence,
production RBAC and cryptographic verification of physical storage files remain
limitations. The synthetic baseline has 18 target rows, 15 observed, three unknown,
two pending requirements, three eligible summaries and one blocked journey.
Tests use isolated hypothetical approved requirements; no source records change.
