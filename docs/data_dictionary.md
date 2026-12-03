# SkillPath AI – Data Dictionary

## 1. Document control

- Dataset version: 1.0.0
- Simulation date: December 7, 2026
- Planning horizon: 12 weeks
- Environment: Synthetic development environment
- Data ownership: Fictional enterprise HR, L&D, managers and technical SMEs
- Data classification: Synthetic test data

## 2. Master data assets

| Dataset | Format | Primary key | Business purpose |
|---|---|---|---|
| employees | CSV | employee_id | Employee master and current role |
| skills | CSV | skill_id | Authoritative competency taxonomy |
| roles | CSV | role_id | Enterprise role definitions |
| employee_journeys | JSON | journey_id | Employee learning journey and target role |
| job_descriptions | JSON | role_id + jd_version | Versioned role requirements |
| role_skills | CSV | role_id + jd_version + skill_id | Target proficiency and importance |
| learning_modules | CSV | module_id | Learning catalogue |
| module_skills | CSV | module_id + skill_id | Expected competency outcomes |
| module_prerequisites | CSV | module_id + prerequisite_module_id | Learning dependencies |
| rubrics | JSON | rubric_id + rubric_version | Practical assessment criteria |

## 3. Evidence data assets

### skill_evidence.json

Grain: One competency observation for one employee, supported by a source document.

| Field | Type | Constraint |
|---|---|---|
| evidence_id | String | Unique and mandatory |
| employee_id | String | Valid employee reference |
| skill_id | String | Valid competency reference |
| skill_name | String | Must match competency master |
| proficiency_level | Integer or null | 0–5; null means unknown |
| confidence | Float | Between 0 and 1 |
| source_id | String | Valid source document |
| source_type | String | Must match document metadata |
| feedback_type | String | Strength, improvement or observation |
| evidence_text | String | Supporting observation |
| effective_at | Timestamp | Observation time |
| available_at | Timestamp | Time observation became accessible |
| review_status | String | Approved or pending |
| record_version | String | Dataset record version |

### source_documents.json

Grain: One metadata record per source document.

Primary key: source_id.

Contains employee reference, document type, title, effective timestamp, availability timestamp, relative file path and record version.

### additional_requirements.json

Grain: One additional competency expectation associated with an employee journey.

Primary key: requirement_id.

Contains employee ID, journey ID, competency ID and name, required level, source ID, requirement type, review status, timestamps and record version.

Additional requirements must be approved before changing an official learning target.

## 4. Schedule data assets

### availability.csv

Grain: One employee per planning week.

Primary key: employee_id + week_start.

| Field | Type | Constraint |
|---|---|---|
| employee_id | String | Valid employee reference |
| week_number | Integer | Within planning horizon |
| week_start | Date | Beginning of weekly bucket |
| week_end | Date | Six days after week_start |
| learning_hours | Float | Non-negative |
| shift_type | String | Consistent with employee master |
| available_at | Timestamp | Availability of calendar information |
| record_version | String | Dataset version |

### schedule_events.json

Grain: One schedule disruption event.

Primary key: event_id.

Contains employee ID, event type, reason category, effective date range, original capacity, revised capacity, event timestamp and record version.

The event timestamp determines when a disruption becomes known. Effective dates determine the affected planning buckets.

Baseline availability must remain unchanged when an event is processed.

## 5. Competency proficiency scale

| Level | Meaning |
|---|---|
| 0 | No demonstrated competency |
| 1 | Beginner |
| 2 | Basic working knowledge |
| 3 | Intermediate independent capability |
| 4 | Advanced capability |
| 5 | Expert capability |
| Null | Insufficient evidence to determine proficiency |

Confidence values are synthetic evidence reliability assumptions, not calibrated statistical probabilities.

## 6. Temporal integrity

Both effective time and information availability time must be respected when constructing historical features.

Post-training outcomes must not be consumed by the initial training recommendation.

## 7. Deliberate negative test fixtures

| Record | Data issue |
|---|---|
| J004 | Missing job-description version |
| EV019 | Proficiency outside valid range |
| EV020 | Confidence outside valid range and conflicting feedback |
| EV021 | Unrecognized competency |
| DOC011 | Synthetic personal-information fixture |
| EV022 | Future-dated post-training outcome |

These records are retained intentionally in source data for downstream validation and leakage-prevention testing.

## 8. Privacy and fairness

All employee information is fictional.

Workload, shift and availability information is used for learning scheduling, not to penalize employee competency or promotion eligibility.

Unknown proficiency must not be automatically replaced by zero.

Learning recommendations and competency assessments require appropriate human review.

## 9. Physical source layout

- data/source/master: Authoritative master datasets
- data/source/evidence: Competency evidence and document metadata
- data/source/documents: Unstructured source documents
- data/source/schedules: Baseline learning availability and disruption events

## 10. Known limitations

The current dataset is designed for functional prototype testing, not statistical model training or population-level fairness measurement.

The evaluation rubrics are generic templates. Module-specific practical assessment details will be developed during the recommendation and evaluation engine implementation.

The full data quality pipeline, feature store, learning recommendation engine and event-driven scheduling engine are not yet implemented.