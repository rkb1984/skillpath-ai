# Privacy, RBAC and DPDP Act controls

This covers Task 3 of the brief: restricting who can see interview notes,
promotion committee inputs and calendar details, plus how the prototype
lines up with India's Digital Personal Data Protection Act, 2023.

We kept it deliberately small. One policy file, one module, one dashboard
page, and a handful of one-line scope filters in the existing pages.

| Piece | Where |
|---|---|
| Policy (roles, categories, demo users, DPDP register) | `config/privacy_policy.yaml` |
| Access checks, masking, retention, audit log | `src/governance/access_policy.py` |
| PII detectors (email, phone, Aadhaar, PAN) | `src/quality/privacy.py` (rule DQ007) |
| Dashboard page | `dashboard/views/privacy_access.py` ("Privacy & Access") |
| Tests | `tests/test_access_policy.py`, `tests/dashboard/test_privacy_access.py` |

## 1. How access is decided

Every piece of sensitive data belongs to a **category**. Source documents
get theirs from `source_type` (e.g. `INTERVIEW_FEEDBACK -> INTERVIEW_NOTES`).
Some individual fields carry one too - `reason_category` on a schedule event
is `CALENDAR_DETAILS`.

A viewer has a **role** (which categories they may read) and a **scope**
(which employees). A record is shown only if both checks pass:

```
allowed = category in role.categories  AND  employee in viewer.scope
```

Anything unknown is denied: a role not in the file, a document type with no
category, a journey we can't map to an employee. Adding a new document type
without classifying it means nobody sees it until someone decides who should.

### Sign-in and "Viewing as"

Nothing renders until someone signs in. Accounts live in a small SQLite
file (`~/skillpath-demo-runs/governance/identity.sqlite`, or
`SKILLPATH_IDENTITY_DB`) next to the access log. They are stored as salted
PBKDF2-SHA256 hashes, so there are no plain-text passwords and no new
dependencies (`src/governance/identity.py`, standard library only).

* Every user in the policy file gets an account on first use, with the demo
  password `auth.demo_password` (or `SKILLPATH_DEMO_PASSWORD`). Change one
  with `python -m src.governance.identity set-password <user_id>`.
* Five wrong passwords lock the account for 15 minutes. The form shows the
  same message for a wrong user id and a wrong password.
* Every sign-in, failed sign-in and sign-out goes to the access log. An
  unknown user id is logged as "unrecognised", never echoed, because people
  sometimes type a password into that field.
* **Viewing as** only works downwards. You can preview someone whose data
  categories *and* employee scope are a subset of yours, e.g. the L&D partner
  previewing a manager or the SME assessor. You can't preview an employee
  (calendar details), the committee (promotion inputs) or the privacy officer
  (access log). Each switch is logged, and every line written during a
  preview carries `preview_by`.
* `SKILLPATH_AUTH_USER` marks a user as already verified upstream (an SSO
  proxy, or the headless test runs). Never set it on a shared deployment.

## 2. Access matrix

| Category | Employee (self) | Manager (team) | L&D partner | SME assessor | Promotion committee | Privacy officer |
|---|---|---|---|---|---|---|
| PROFILE (resume, project history) | yes | yes | yes | - | yes | - |
| INTERVIEW_NOTES | - | yes | yes | - | - | - |
| WORK_CONTEXT (Week-1 notes, PoC brief, KT) | yes | yes | yes | yes | - | - |
| PROMOTION_INPUTS (appraisal, 360) | - | - | - | - | yes | - |
| ASSESSMENT_RESULTS | yes | yes | yes | yes | yes | - |
| CALENDAR_DETAILS (why hours dropped) | yes | - | - | - | - | - |
| CAPACITY (hours per week) | yes | yes | yes | - | - | - |
| LEARNING_PLAN | yes | yes | yes | yes | yes | - |
| ACCESS_AUDIT | - | - | - | - | - | yes |

The three restrictions the brief calls out:

* **Interview notes** - hiring manager and L&D partner only. The new joiner
  sees the gaps in their plan, not the raw interviewer comments.
* **Promotion committee inputs** - committee only. The reporting manager
  and L&D work from the derived readiness gap, never the raw 360 text.
* **Calendar details** - nobody but the employee sees *why* their hours
  dropped (leave, shift, travel). Managers and L&D see only the hours,
  which is all the scheduler needs. On the Dynamic Replanning page the
  reason shows as `[RESTRICTED]`.

Pages are gated per role too (an employee gets the Planner, Schedule and
Privacy pages only), and journey pickers on the Planner, Schedule,
Replanning and Assessment pages only list journeys in the viewer's scope.

## 3. Privacy scrubbing at the quality gate

Before anything reaches Silver, free text is scanned and masked (rule
DQ007): email, Indian mobile numbers, **Aadhaar** (12 digits, 4-4-4) and
**PAN** (`AAAPA9999A`). The quality report keeps counts per category, never
the values. Case 4's exposed email (DOC011) shows up as `[REDACTED_EMAIL]`.

The dashboard only reads these scrubbed Silver documents. RBAC is a second
layer on top - masking protects against leaks, roles protect against
people seeing things they don't need.

## 4. DPDP Act 2023 mapping

**Lawful basis.** We rely on **s.7(i)** (legitimate use for employment
purposes, including a benefit the employee asks for, such as a promotion
nomination), not consent. Consent from an employee to an employer is hard
to call "free" under s.6, and building on it would be fragile.

| Obligation | What the prototype does |
|---|---|
| Purpose limitation, minimisation (s.4, s.8(7)) | One purpose per category in the register; calendar reasons are masked because planning only needs hours |
| Accuracy (s.8(3)) | Quality gates quarantine contradictory / malformed records (Case 4) before they can drive a plan |
| Security safeguards (s.8(5)) | Role + scope checks, deny-by-default, PII masked before Silver |
| Breach readiness (s.8(6)) | Every access decision is logged (who, what, when, allowed or not) - no content in the log |
| Erasure on purpose served (s.8(7)) | Retention days per category; the page shows a "retain until" date per record |
| Rights and grievance (s.11-s.13) | Employee can download a summary of what is held and why, and raise a correction / erasure / grievance request (logged for the privacy officer) |

s.11 and s.12 strictly apply to consent-based processing, so for s.7(i)
data they're not mandatory. We offer them anyway - it's cheap, and the
s.8(3) accuracy duty means we want employees to flag wrong data.

The DPDP Rules, 2025 ask for access logs to be kept for at least a year;
the register sets `ACCESS_AUDIT` retention to 365 days.

## 5. What this is not

* **Not enterprise identity.** Local accounts with one shared demo password
  are enough to show role separation, but production would use SSO / the HR
  directory (with MFA), and the same `can_view` checks would sit in the API,
  not just the UI.
* **The audit log is a local JSONL file** (outside the repo, under
  `~/skillpath-demo-runs/governance/`). Production would use an
  append-only store.
* **Regex PII detection** misses names and free-form identifiers. A
  production system would add an NER-based detector.
* **No encryption at rest** in the prototype - synthetic data only.
