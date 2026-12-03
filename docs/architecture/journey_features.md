# Journey-specific features — checkpoint 6.4

Journey feature contract 1.0.0 consumes the target and competency feature
contracts 1.0.0 from the same corrected quality 1.0.1 release. Run
`python -m src.features.journey_cli --release-id "$STORAGE_RELEASE_ID"`.
This is a read-only preview, not a persistent feature store or an employment decision.

## Grain and source mapping

Skill interpretation: journey × employee × skill × release decision context.
Context: journey × employee × release decision context. The envelope retains
Bronze, Silver, storage, cutoff, feature versions, half-life and Silver hash.
The adapter reuses target_cli.preview, validates release lineage and reads
employee_journeys, employees, skills, additional_requirements, source_documents,
selected_jds, role_skills and job_descriptions using fully consumed read-only
DuckDB queries. Current role matrix selection uses approved selected JD versions,
JD and matrix effective dates at the cutoff's local date and JD availability at
or before the exact cutoff. Current-role master assignments are snapshot values;
no role assignment history or independent approval timestamps are available.

## Feature dictionary and rules

| Field | Meaning / formula |
|---|---|
| comparison_basis | FORMAL_TO_RESOLVED for onboarding; CURRENT_ROLE_TO_RESOLVED for promotion/PoC |
| previous_requirement | Formal onboarding target or selected current-role requirement; null if absent |
| formal_target / target_level | Original target JD and resolved active target from 6.3 |
| transition_status | NEW / REMOVED / INCREASED / DECREASED / UNCHANGED_REQUIREMENT |
| requirement_delta | Resolved minus previous requirement, null when either is absent |
| week1_resolved_target | Onboarding formal target merged with approved WEEK1_UNSAID requirements only |
| week1_requirement_delta | Week-1 resolved minus formal target; null if either absent |
| week1_approved_requirement_ids | Approved Week-1 requirement IDs from 6.3 lineage |
| current_role_lineage | Selected current-role matrix and JD identifiers, dates, level and weight; null if absent/not applicable |
| target_feature | Full unchanged 6.3 feature, including evidence and additional lineage; null for removed requirements |
| skill_category / taxonomy_version | Skill taxonomy metadata |
| development_action | DEVELOP for known positive gap, ASSESS for unknown required proficiency, NO_GAP for attained target, NOT_REQUIRED for removed or zero target |
| pending_requirements | Separate review-only records, with type and existing active target; never alter features |
| transition_counts | Counts by transition classification |
| calendar_days_to_target | Target local date minus cutoff local date; signed calendar-day context, not capacity or feasibility |
| poc_brief_lineage | Visible same-employee POC_BRIEF source IDs, versions and timestamps; metadata only |
| target_summary | Unchanged 6.3 aggregate coverage and attainment bounds |

New/removed requirements have null numeric deltas, not imputed zero levels.
Onboarding Week-1 delta is separate from other approved additions. Promotion and
PoC compare current-role expectations to resolved targets, not actual capability.
PoC stack is a structured role-skill proxy, not a complete tool inventory or
an automated extraction from the brief. Brief metadata is employee-scoped because
source_documents has no journey ID; multiple PoC briefs would require explicit
journey linkage before production use. Current-role-only skills are not training
requirements for the target journey. The deadline context is not an urgency score;
capacity-aware scheduling and urgency are addressed in checkpoint 6.5.

## Verification and safeguards

No schedule attributes enter competency arithmetic. No target/summary records
are emitted for blocked journeys. Pending approvals remain review-only. Duplicate
keys and identity mismatches fail closed. Inputs from 6.3 are trusted validated
contracts; no reapproval or independent historical replay. No raw text is emitted.
Baseline: 20 interpretation rows = 18 active target rows + 2 current-role-only
PoC rows; 3 contexts, 2 pending, 1 blocked, 11 DEVELOP and 3 ASSESS actions.
The current role snapshot, uncalibrated scores, approval history, RBAC and physical
storage integrity limitations persist. Human review remains mandatory. The output
must not be used to rank employees, decide promotion or probation, or approve assignments.
