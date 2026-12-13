# SkillPath AI – Data Quality, Privacy and Silver Transformation

## 1. Purpose

The data quality layer establishes whether ingested enterprise information is suitable for subsequent competency assessment, learning recommendation and capacity-constrained learning planning.

It separates source preservation from business validation and prevents invalid, unauthorized or temporally unavailable information from being used without appropriate controls.

## 2. Architectural position

The quality pipeline consumes an explicitly selected and independently verified Bronze snapshot.

The output consists of validated Silver datasets, sanitized documents, quarantine references, deferred record references, planning eligibility information and a quality execution report.

The initial implementation requires a complete batch snapshot containing all registered source files. Partial and individual event snapshots are not used as baseline quality inputs.

## 3. Executable data contracts

Pydantic v2 models define the expected structure of 15 structured datasets.

The contracts enforce required fields, permitted data types, proficiency ranges, confidence ranges, learning duration constraints, review statuses and timezone-aware timestamps.

Unknown proficiency is represented using null and is not automatically interpreted as zero.

CSV source values are converted into their declared business data types.

## 4. Data quality rule catalogue

| Rule | Description |
|---|---|
| DQ001 | Required-field and schema validation |
| DQ002 | Missing, inactive or outdated JD version |
| DQ003 | Invalid proficiency range |
| DQ004 | Invalid learning module duration |
| DQ005 | Invalid foreign-key reference |
| DQ006 | Circular module prerequisites |
| DQ007 | Supported PII detection and redaction |
| DQ008 | Contradictory competency observations |
| DQ009 | Invalid or missing learning availability |
| DQ010 | Duplicate business identifiers |
| DQ011 | Competency or master-data semantic mismatch |
| DQ012 | Invalid confidence range |
| DQ013 | Invalid temporal relationship |
| DQ014 | Information unavailable at decision cutoff |
| DQ015 | Invalid or unavailable assessment rubric |
| DQ016 | Pending human approval |
| DQ017 | Invalid document provenance |
| DQ018 | Bronze snapshot integrity failure |

DQ007 and DQ016 represent privacy and approval controls rather than automatic quarantine conditions. In the current implementation, these are reflected through privacy redaction counts and review status attributes. Missing availability is additionally reflected through planning eligibility reason codes.

## 5. Record dispositions

Accepted records satisfy the applicable schema and business validation rules.

Quarantined records contain validation failures that prevent their use in downstream processing.

Deferred records are excluded from baseline consumption because their business information is unavailable at the decision cutoff.

Pending-review records may be accepted structurally but are not automatically authorized for competency target changes.

Critical master-data failures stop successful Silver publication.

## 6. Temporal integrity

The baseline simulation cutoff is December 7, 2026, at 09:00 IST.

Evidence and document metadata are evaluated against their effective and availability timestamps.

Future assessment records and corresponding text documents are excluded from baseline Silver consumption.

Future schedule disruption events are maintained in a separate event backlog and are not applied to baseline learning availability.

Downstream feature engineering must additionally enforce point-in-time selection of authoritative master versions and decision-time-eligible evidence.

## 7. Privacy and data minimization

The prototype uses synthetic employee identifiers.

Pattern-based privacy scrubbing detects supported email addresses, common Indian mobile telephone number formats, Aadhaar numbers and PAN within designated narrative fields and unstructured text documents.

Role-based visibility (interview notes, promotion committee inputs, calendar details) and the DPDP Act mapping are described in [privacy_rbac_dpdp.md](privacy_rbac_dpdp.md).

Redaction tokens replace detected values.

Quality reporting records redaction categories and counts rather than the original detected PII values.

Quarantine artifacts retain source references and validation rule identifiers instead of duplicating complete rejected payloads.

The implementation is a limited privacy-scrubbing prototype, not a comprehensive anonymization or data loss prevention solution.

## 8. Record-level provenance

Accepted structured records contain a lineage object identifying the Bronze snapshot, original source path and one-based source record number.

Quarantined and deferred records retain equivalent source references.

This enables authorized investigation of original source observations without unnecessarily duplicating raw content.

## 9. Planning eligibility

An employee journey may proceed to further planning only when the required journey definition is valid, learning availability is sufficiently complete and approved numerical competency evidence is available.

A status of READY_FOR_REVIEW does not authorize promotion or employment-related decisions.

Blocked journeys require additional data correction or human review.

The prototype does not interpret employee unavailability as an indication of low competency.

## 10. Operational monitoring

The quality report contains input, accepted, quarantined and deferred record counts, privacy redaction counts, selected dataset versions, employee planning eligibility and processing duration.

The pipeline enforces structured record reconciliation:

Input records = accepted records + quarantined records + deferred records.

Pending-review records are included within accepted records.

The monitoring utility displays these metrics for an explicitly selected successful quality execution.

## 11. Expected baseline results

The synthetic baseline comprises 241 structured records and 12 unstructured source documents.

The expected structured record reconciliation is:

- Accepted: 235
- Quarantined: 4
- Deferred: 2
- Pending human review: 5, included within accepted records

Eleven sanitized documents are expected to be published.

Three employee journeys are expected to be ready for further planning review, while the deliberately malformed fourth journey is blocked.

These expected values must be verified against the actual local execution report and automated test results.

## 12. Automated verification

Integration tests cover schema validation, invalid competency observations, contradictory feedback, missing and outdated job descriptions, inactive rubrics, privacy redaction, temporal deferral, record-level lineage, duplicate evidence, missing capacity, circular prerequisites and corrupted or incomplete Bronze snapshots.

Tests use isolated temporary directories.

The Session 4 test implementation contains 32 tests, bringing the expected cumulative regression suite to 69 tests.

## 13. Architectural decisions

ADR-007: Use executable Pydantic contracts for structured source datasets.

ADR-008: Require explicit full Bronze snapshots for baseline validation.

ADR-009: Separate critical master-data failures from transactional record quarantine.

ADR-010: Preserve unknown competency values without zero imputation.

ADR-011: Publish privacy-aware quarantine references rather than duplicate raw records.

ADR-012: Separate future evidence from invalid evidence.

ADR-013: Preserve human approval status and employee planning eligibility.

ADR-014: Require successful quality completion reports before downstream consumption.

## 14. Governance and access control

The proposed enterprise access model distinguishes employees, managers, L&D administrators, subject matter experts and data stewards.

Access to raw evidence and quarantine artifacts is restricted in the proposed design.

Human reviewers retain responsibility for competency approval, practical assessment and employment-related decisions.

Authentication, authorization enforcement, retention policies, encryption and formal privacy compliance verification are outside the current prototype implementation.

## 15. Known limitations and improvement backlog

- Privacy detection is limited to supported patterns and designated text fields.
- Same-effective-time conflict detection is cutoff-aware as of quality rules 1.0.1. Duplicate-ID detection still operates across the entire raw snapshot. Historical replay must use the matching Bronze snapshot and cutoff.
- Historical JD and rubric records require controlled version selection by downstream consumers.
- Rubrics currently rely on effective dates rather than independently recorded availability timestamps.
- The current rule for schedule events primarily supports reductions in learning capacity.
- Silver outputs are versioned by quality run ID, but output deduplication is not implemented.
- Successful publication relies on the quality report completion marker rather than a distributed or crash-durable transaction.
- Formal role-based access control and privacy retention policies are not yet enforced.
- More comprehensive fairness, adversarial data quality and leakage tests are required in subsequent development phases.
- Quality rule identifiers are currently implemented in application code rather than an independently managed rule registry.

## 16. Downstream integration

Session 5 will consume a successful Silver quality run to establish analytical storage, transactional metadata and retrieval-ready document storage.

Downstream consumers must use the quality run identifier, decision cutoff and successful completion report to select a consistent input dataset.
## Session 6.1 — Temporal conflict detection

DQ008 groups numerical observations by employee, skill and effective instant only when both effective and availability timestamps are timezone-aware and no later than the decision cutoff, and availability is not earlier than effectiveness. The cutoff is inclusive. Malformed timestamps remain subject to schema and temporal validation. The conservative policy still includes visible malformed numerical observations (e.g. proficiency 9) and does not resolve conflicting feedback automatically.

Quality rules version 1.0.1 changes decision semantics, not dataset schemas. The storage loader accepts both 1.0.0 and 1.0.1 for historical compatibility; new feature work should use a rebuilt 1.0.1 release. Never overwrite older releases.

This fix does not establish full bitemporal history: approval status lacks a separate approval timestamp, duplicate-ID checks are snapshot-wide, and source document visibility must be considered when extending the quality contract.
