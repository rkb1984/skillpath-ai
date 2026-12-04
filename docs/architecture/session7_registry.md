# Session 7 feature registry reference

Generated from `src.features.publication.registry()`; schema reference only, not feature values. Registry SHA-256: `ffcf29b79eaefd2264e8775f2bc4a3296d9ba893883609abb18114bfda6bda6d`.

Types: s=string, n=number, i=integer, b=boolean, a=array, o=object. Offline arrays/objects are canonical JSON text; all rows retain canonical JSON. Nullability is logical.

## actions

Primary key: `journey_id, skill_id`; purpose: **development planning only**. Source checkpoint: 6.5. Definition: [planning_features.md](planning_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `journey_id` | s | no |
| `employee_id` | s | no |
| `skill_id` | s | no |
| `skill_name` | s | no |
| `development_action` | s | no |
| `target_feature` | o | no |
| `planning_days` | i | no |
| `weighted_shortfall_per_week` | n | yes |
| `catalog_candidate_ids` | a | no |
| `reference_module_id` | s | yes |
| `assessment_duration_hours` | n | yes |

## blocked

Primary key: `journey_id`; purpose: **eligibility control**. Source checkpoint: 6.4. Definition: [journey_features.md](journey_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `journey_id` | s | no |
| `employee_id` | s | no |
| `planning_status` | s | no |

## capacity

Primary key: `journey_id`; purpose: **scheduling only**. Source checkpoint: 6.5. Definition: [planning_features.md](planning_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `journey_id` | s | no |
| `employee_id` | s | no |
| `window_start` | s | no |
| `deadline_exclusive` | s | no |
| `calendar_days_to_target` | i | no |
| `planning_days` | i | no |
| `full_weeks` | i | no |
| `missing_calendar_days` | i | no |
| `partial_weeks` | a | no |
| `weekly_capacity` | a | no |
| `full_bucket_capacity_hours` | n | no |
| `deadline_capacity_hours` | n | yes |
| `calendar_complete` | b | no |
| `deadline_state` | s | no |

## competency

Primary key: `employee_id, skill_id`; purpose: **development evidence**. Source checkpoint: 6.2. Definition: [competency_features.md](competency_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `employee_id` | s | no |
| `skill_id` | s | no |
| `proficiency` | n | yes |
| `evidence_confidence` | n | yes |
| `freshness` | n | yes |
| `latest_evidence_age_days` | n | yes |
| `evidence_count` | i | no |
| `evidence_ids` | a | no |
| `evidence_lineage` | a | no |
| `status` | s | no |

## journey_contexts

Primary key: `journey_id`; purpose: **development context**. Source checkpoint: 6.4. Definition: [journey_features.md](journey_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `journey_id` | s | no |
| `employee_id` | s | no |
| `journey_type` | s | no |
| `current_role_id` | s | no |
| `target_role_id` | s | no |
| `target_jd_version` | s | no |
| `start_date` | s | no |
| `target_date` | s | no |
| `calendar_days_to_target` | i | no |
| `transition_counts` | o | no |
| `development_count` | i | no |
| `assessment_count` | i | no |
| `week1_approved_skill_count` | i | no |
| `poc_brief_lineage` | a | no |
| `target_summary` | o | no |

## journey_features

Primary key: `journey_id, skill_id`; purpose: **transition explanation**. Source checkpoint: 6.4. Definition: [journey_features.md](journey_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `journey_id` | s | no |
| `employee_id` | s | no |
| `journey_type` | s | no |
| `skill_id` | s | no |
| `skill_name` | s | no |
| `skill_category` | s | no |
| `taxonomy_version` | s | no |
| `comparison_basis` | s | no |
| `previous_requirement` | i | yes |
| `formal_target` | i | yes |
| `target_level` | i | yes |
| `transition_status` | s | no |
| `requirement_delta` | i | yes |
| `week1_resolved_target` | i | yes |
| `week1_requirement_delta` | i | yes |
| `week1_approved_requirement_ids` | a | no |
| `current_role_lineage` | o | yes |
| `target_feature` | o | yes |
| `development_action` | s | no |

## modules

Primary key: `module_id`; purpose: **catalog dependencies**. Source checkpoint: 6.5. Definition: [planning_features.md](planning_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `module_id` | s | no |
| `module_name` | s | no |
| `module_version` | s | no |
| `duration_hours` | n | no |
| `rubric_id` | s | no |
| `rubric_version` | s | no |
| `skill_mappings` | a | no |
| `direct_prerequisite_ids` | a | no |
| `transitive_prerequisite_ids` | a | no |
| `prerequisite_depth` | i | no |
| `prerequisite_hours` | n | no |
| `closure_hours` | n | no |
| `critical_path_hours` | n | no |
| `prerequisite_order` | a | no |

## pending

Primary key: `requirement_id`; purpose: **human review only**. Source checkpoint: 6.4. Definition: [journey_features.md](journey_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `requirement_id` | s | no |
| `journey_id` | s | no |
| `employee_id` | s | no |
| `skill_id` | s | no |
| `required_level` | i | no |
| `source_id` | s | no |
| `record_version` | s | no |
| `effective_at` | s | no |
| `available_at` | s | no |
| `review_status` | s | no |
| `requirement_type` | s | no |
| `active_target` | i | yes |
| `review_only` | b | no |
| `modifies_active_target` | b | no |

## target_summaries

Primary key: `journey_id`; purpose: **development context only**. Source checkpoint: 6.3. Definition: [target_features.md](target_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `journey_id` | s | no |
| `employee_id` | s | no |
| `required_skills` | i | no |
| `observed_skills` | i | no |
| `unknown_skills` | i | no |
| `total_weight` | n | no |
| `observed_weight` | n | no |
| `weighted_coverage` | n | yes |
| `attainment_lower` | n | yes |
| `attainment_upper` | n | yes |
| `complete_evidence_attainment` | n | yes |
| `development_gap_count` | i | no |
| `strength_count` | i | no |

## targets

Primary key: `journey_id, skill_id`; purpose: **development gaps**. Source checkpoint: 6.3. Definition: [target_features.md](target_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `journey_id` | s | no |
| `employee_id` | s | no |
| `skill_id` | s | no |
| `formal_target` | i | yes |
| `target_level` | i | no |
| `importance_weight` | i | no |
| `formal_lineage` | o | yes |
| `additional_lineage` | a | no |
| `skill_name` | s | no |
| `proficiency` | n | yes |
| `gap` | n | yes |
| `attainment` | n | yes |
| `weighted_shortfall` | n | yes |
| `status` | s | no |
| `evidence_confidence` | n | yes |
| `freshness` | n | yes |
| `evidence_ids` | a | no |
| `evidence_lineage` | a | no |

## weekly_capacity

Primary key: `journey_id, week_start`; purpose: **scheduling only**. Source checkpoint: 6.5. Definition: [planning_features.md](planning_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `journey_id` | s | no |
| `employee_id` | s | no |
| `week_number` | i | no |
| `week_start` | s | no |
| `week_end` | s | no |
| `available_at` | s | no |
| `record_version` | s | no |
| `learning_hours` | n | no |
| `cumulative_hours` | n | no |

## workloads

Primary key: `journey_id`; purpose: **reference scenario only**. Source checkpoint: 6.5. Definition: [planning_features.md](planning_features.md). Temporal context: `manifest.metadata.lineage.decision_cutoff`.

| Field | Type | Nullable |
|---|---|---|
| `journey_id` | s | no |
| `employee_id` | s | no |
| `reference_module_order` | a | no |
| `reference_workload_hours` | n | no |
| `uncovered_development_skills` | a | no |
| `assessment_count` | i | no |
| `assessment_hours_included` | b | no |
| `reference_slack_hours` | n | yes |
| `reference_utilization` | n | yes |
| `reference_capacity_status` | s | no |
| `schedule_feasibility` | s | no |
