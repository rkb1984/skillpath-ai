---
title: "SkillPath AI - Architecture & Pipeline Report"
lang: en
---

<div class="cover">
<div class="org">BITS PILANI · WORK INTEGRATED LEARNING PROGRAMMES</div>
<div class="course">AIML ZG509 - Architecting AI Systems · Assignment I</div>
<p class="name">SkillPath AI</p>
<p class="subtitle">End-to-end data and feature pipeline for an AI-enabled L&amp;D competency, onboarding and career-progression system</p>
<p class="kind">Architecture &amp; Pipeline Report</p>

<div class="kpis">
<div class="kpi"><b>13 / 13</b><span>pipeline stages pass in an isolated run</span></div>
<div class="kpi"><b>202</b><span>feature records, identical offline and online</span></div>
<div class="kpi"><b>6 / 6</b><span>shift and leave counterfactuals leave the plan unchanged</span></div>
<div class="kpi"><b>6</b><span>role types with deny-by-default access and sign-in</span></div>
</div>

<div class="abstract">

**Abstract.** SkillPath AI turns synthetic employee evidence, job descriptions, course catalogues and
workload signals into traceable competency gaps, prerequisite-ordered learning plans, rubric-based
evaluation specs and finite-capacity schedules. When availability changes, it recalculates the remaining
learning. The quality gates quarantine malformed inputs and mask PII before anything reaches Silver. Role-based
access, sign-in and a DPDP processing register limit who sees interview notes, promotion inputs and
calendar details. Counterfactual and cohort checks show that rotational shifts and approved leave move dates,
never the plan itself. Continual-learning triggers watch for evolving JDs, promotion-bar changes, new tech
stacks and recurring slippage. The engine is deliberately deterministic (rules plus a greedy scheduler,
no external LLM), so every number in this report can be reproduced from a pipeline run.

</div>

<div class="meta">Prepared by the SkillPath AI project team · Academic prototype · December 2026<br>
All people, documents and figures are synthetic. Results describe this local dataset, not real learning outcomes.</div>
</div>

# <span class="tag">EXECUTIVE SUMMARY</span>Scope, outcomes and report map

The enterprise L&D team needs individual learning plans that keep up with changing business commitments.
SkillPath AI keeps three things apart: **what someone needs to learn** (competency evidence against an
approved target), **when they can learn it** (weekly capacity) and **who decides** (humans approve, the
system drafts). The rules stay transparent and repeatable, and no model API key is needed.

| Measured result | Evidence |
|---|---|
| 13 / 13 pipeline stages, about 7.8 s of stage time | Isolated runner in a fresh workspace; logs, return codes and timings recorded per stage |
| 241 structured records = 235 accepted + 4 quarantined + 2 deferred | Quality gate DQ001-DQ018; 11 of 12 documents published sanitized |
| 202 feature records in 12 families, offline = online | Same canonical transform materialized to Parquet/DuckDB and SQLite; independent audit |
| 3 plans with 100% development-gap coverage (11/11 skills) | J001 24 h, J002 20 h, J003 46 h; 19 module rubrics, 3 diagnostic requests |
| 3 schedule events → 3 versioned redrafts, 0 duplicates on replay | Required 90 h; allocated 80 h → 65 h after events; shortage 10 h → 25 h |
| Sign-in plus role and scope checks on every page, record and field | 6 role types, 9 demo users, access log; interview notes, promotion inputs and calendar reasons restricted |
| Fairness: 6/6 counterfactuals identical; decision and scheduling parity 1.0 | Rotational shift vs day shift, approved leave vs none |
| Drift: 6 trigger types; 1 fires on the baseline run, 8 under the what-if scenario | Feature release diff, JD evolution, promotion bar, new tech stack, slippage, stale evidence |

| Section | Brief task (weight) |
|---|---|
| 1. CONOPS, personas, run modes, metrics | Task 1 (15%) |
| 2. Ingestion and storage architecture | Task 2 (part of 30%) |
| 3. Data quality, privacy, RBAC and DPDP | Task 3 (part of 30%) |
| 4. Features, feature store, skew / leakage / fairness safeguards | Task 4 (20%) |
| 5. Plan, rubric, scheduling and event-driven replanning | Task 5 (20%) |
| 6. Orchestration, versioning, monitoring and drift | Task 6 (15%) |
| 7. Dashboard and demo walkthrough · 8. Validation, trade-offs, limitations | All |

<div class="note">
<b>Boundaries.</b> Synthetic data and demo identities only: no live HR connectors, no enterprise SSO, no
real assessment execution and no automatic employment decision. The system recommends and drafts. People
review and approve; it never approves a promotion or fails a probation.
</div>

# <span class="tag">TASK 1 · 15%</span>Concept of operations

The planning unit is an **employee journey**: one person, a target role or assignment, a deadline,
approved requirements and a finite learning calendar.

| Journey | Inputs and objective | Decision boundary |
|---|---|---|
| J001 · new-hire onboarding | Résumé, interview feedback, JD, Week-1 "unsaid" expectations. Close the readiness gaps for the new role | Only approved additions change the formal target |
| J002 · internal promotion | Current and target JD, role skills, appraisal and 360 feedback. Development needs for the bigger scope | No promotion ranking or automatic promotion |
| J003 · work-stack / PoC shift | Current stack, PoC brief, KT notes, tight delivery window. Fast ramp-up under limited capacity | No automatic assignment approval; shortages stay visible |
| J004 · malformed case | Missing JD version and other deliberately invalid fixtures | Blocked from actionable planning until corrected |

## Personas and decision rights

| Persona | Can do | Cannot do |
|---|---|---|
| Employee | See their own plan, schedule and permitted evidence; raise correction, erasure or grievance requests | Override targets; see other people's data |
| Reporting / hiring / PoC manager | Review plans and workload for their team; approve or reject within scope | Approve a plan they created; read leave reasons or promotion inputs |
| L&D partner | Request batch or on-demand drafts, submit for review, manage the catalogue | See calendar reasons or committee inputs |
| SME assessor | Specify practical tasks and assess against the approved rubric | See interview notes or other people's profiles |
| Promotion committee | Read appraisal and 360 inputs for nominees | Change learning plans |
| Privacy officer / data steward | Maintain sources, quality rules, the DPDP register and the access log | Read personal content beyond what the role needs |

**Human-AI posture.** The engine recommends and drafts; people review and approve. Approval is never automatic,
including after an event-driven redraft. An infeasible plan cannot be approved. Unknown assessment effort has to
be acknowledged explicitly before approval.

## Run modes

| Mode | Trigger | Result |
|---|---|---|
| Batch | Pre-joining preparation, periodic promotion sweep | Complete source snapshot → validated release → candidate plans |
| On-demand | Week-1 check-in, promotion nomination, PoC tagging | Scoped, release-pinned read through the same services |
| Event-driven | Release crunch, leave, PoC deadline shift | Validated remaining-work draft with a versioned timeline diff |
| Historical replay | Explicit release ID | Same inputs, same outputs; never silently switches to a newer release |

## Success metrics: proposed targets and measured results

| Metric (formula) | Target | Measured on this prototype |
|---|---|---|
| Plan relevance = covered DEVELOP skills / all DEVELOP skills | ≥ 95% | 100% (11/11) for all three actionable journeys |
| Rubric clarity = valid mapped rubrics / selected modules | 100% | 19/19 modules bound to an exact approved rubric version |
| Skill lift = post-training score − pre-training score | > 0 per module | Not measured: assessments are specified, not executed |
| Schedule-update latency | p95 < 1 s | Event delivery mean 24.4 ms, max 37.0 ms (6 deliveries) |
| **Fairness parity** across shift and leave cohorts (ratio of cohort means) | 0.8 - 1.25 on decision and scheduling metrics | 1.0 coverage and 1.0 capacity-adjusted allocation for both splits (§4.4) |
| Auditability = decisions traceable to release, input and rubric hashes | 100% | Every revision carries release ID, cutoff, input/decision/schedule hashes; access log for every view |

**Must-not-do.** Never auto-approve promotions or fail probation. Never infer competency from
workload, shift or leave. Never use post-cutoff outcomes or pending targets in a decision. Never show
interview notes, promotion inputs or calendar reasons outside the roles allowed to see them. Never invent
assessment durations, scores or dates.

# <span class="tag">TASK 2 · INGESTION &amp; STORAGE</span>As-built architecture

<figure>
<img src="figures/01_as_built_system.svg" alt="As-built system">
<figcaption>Figure 1. Logical component view. Batch, on-demand and event paths share the same business services.</figcaption>
</figure>

A Python 3.12 **modular monolith** keeps infrastructure and integration overhead low for a small prototype.
Typed contracts, independent validators and clear transaction boundaries leave room to split it into services later.

## Sources

| Category | Sources in the prototype |
|---|---|
| Role and competency data | Versioned JDs, role skill matrix (target level and weight), skills taxonomy |
| Learning catalogue | 25 modules with durations, prerequisite graph, module-skill map, approved rubrics |
| Schedule and workload signals | Weekly learning availability (shift type), schedule events: operational peak, approved unavailability, release crunch |
| Unstructured / semi-structured | Résumés, interview feedback, Week-1 notes, appraisal and 360 notes, PoC briefs, KT documents, assessments |

<figure>
<img src="figures/02_data_ingestion_storage.svg" alt="Ingestion and storage">
<figcaption>Figure 2. Source categories, quality dispositions and physical stores. Bronze keeps the original files; only validated, sanitized Silver content flows downstream.</figcaption>
</figure>

## Storage layers and why each tool

| Layer | Technology | Contract | Why this choice |
|---|---|---|---|
| Bronze | File system, content-addressed snapshots | 27 registered files, source manifest, SHA-256 snapshot ID | Immutable raw copy for replay and audit; nothing to operate |
| Silver | Validated JSON per quality run | Accepted / quarantined / deferred, sanitized text, lineage to Bronze path and row | Small, diffable, easy to inspect for a 4-case dataset |
| OLAP | Parquet + DuckDB | Read-only release for feature transforms and analytics | Columnar, embedded, fast SQL joins, no server |
| Vector / document | ChromaDB + TF-IDF | Sanitized evidence chunks with employee and source metadata | Local persistent index; lexical baseline needs no model download |
| OLTP | SQLite | Plans, revisions, review history, event receipts, sign-in accounts | ACID transactions and foreign keys in one file; `BEGIN IMMEDIATE` for local concurrency |

Ingestion is registry-driven. It restricts paths and formats, retries transient reads a bounded number of
times, gives every run a distinct ID, reuses content, publishes by staging then renaming, and writes failed-run
reports and JSONL logs. Each source record carries the employee, document type, version, effective time and
availability time. The availability time is what makes point-in-time correctness possible later on.

<p class="evidence">Evidence: bronze_ingestion.md, storage_architecture.md, data_dictionary.md; isolated pipeline stages 01-03.</p>

# <span class="tag">TASK 3 · QUALITY</span>Quality gates and quarantine

Quality runs on a complete, verified Bronze snapshot. Pydantic v2 checks fields and business types, and
cross-dataset rules enforce foreign keys, temporal eligibility and approved master versions.
A critical master failure stops publication. A failing record is quarantined, a future-dated one is deferred,
and a pending approval is kept apart from active targets.

| Rules | Checks |
|---|---|
| DQ001-DQ006 | Schema, JD validity, proficiency range, module duration, foreign keys, acyclic prerequisite graph |
| DQ007-DQ012 | PII masking (email, phone, **Aadhaar, PAN**), contradictory observations, availability, duplicate IDs, semantic consistency, confidence range |
| DQ013-DQ018 | Temporal integrity, cutoff visibility, rubric validity, pending approval, document provenance, Bronze integrity |

| Synthetic fixture | Treatment |
|---|---|
| J004 missing JD version | BLOCKED: no actionable plan |
| EV019 invalid proficiency / EV020 invalid confidence and conflicting feedback / EV021 unknown competency | Quarantined with rule IDs and source references |
| DOC011 synthetic e-mail address | Redacted to `[REDACTED_EMAIL]` before Silver |
| EV022 / DOC012 post-training result dated after the cutoff | Deferred: kept out of the baseline (leakage guard) |

**Reconciliation.** 241 structured records = 235 accepted + 4 quarantined + 2 deferred. 11 sanitized documents
are published from 12 inputs. 3 journeys go on to planning and 1 is blocked. A steward fixes the source and
republishes a new version. The pipeline never silently coerces a bad value or fills in missing hours.

# <span class="tag">TASK 3 · GOVERNANCE</span>Privacy, RBAC and DPDP Act controls

## Who can see what

Every sensitive item has a **data category**. A document gets one from its type, and some fields carry their
own: a schedule event's `reason_category` is CALENDAR_DETAILS. A viewer has a **role**, which sets the
categories they can read, and a **scope**, which sets the employees they cover. Something is shown only if both
checks pass. Anything unknown is denied: an unknown role, an unclassified document type, or a journey that
can't be mapped to an employee.

| Category (examples) | Employee (self) | Manager (team) | L&D | SME | Committee | Privacy officer |
|---|---|---|---|---|---|---|
| Profile (résumé, project history) | ✓ | ✓ | ✓ | - | ✓ | - |
| **Interview notes** | - | ✓ | ✓ | - | - | - |
| Work context (Week-1, PoC brief, KT) | ✓ | ✓ | ✓ | ✓ | - | - |
| **Promotion inputs** (appraisal, 360) | - | - | - | - | ✓ | - |
| Assessment results | ✓ | ✓ | ✓ | ✓ | ✓ | - |
| **Calendar details** (why hours dropped) | ✓ | hours only | hours only | - | - | - |
| Capacity and learning plan | ✓ | ✓ | ✓ | plan only | plan only | - |
| Access log | - | - | - | - | - | ✓ |

The rules apply at three levels. **Pages**: each role only gets its own pages. **Records**: out-of-scope
journeys are filtered and restricted documents are listed but stay closed. **Fields**: the leave or workload
reason shows as `[RESTRICTED]` to managers and L&D, who still see the hours they need for planning.
The whole policy is one YAML file. Adding a role or a document type is a reviewed configuration change, not
a code change.

## Sign-in and "Viewing as"

<div class="new">
The dashboard opens on a sign-in page. Accounts are stored in a small SQLite file as <b>salted
PBKDF2-SHA256 hashes</b>, using only Python's standard library, so there are no new dependencies. Five failed
attempts lock an account for 15 minutes. The form shows the same message for a wrong user ID and a wrong
password, and every sign-in, failure and sign-out is logged. <b>Viewing as</b> lets a signed-in user preview
someone with <i>narrower</i> access only. The target's categories and employees must be a subset of the
user's, so the L&D partner can preview a manager or the SME but not an employee, the committee or the
privacy officer. Each switch is logged, and every log line written during a preview records who was
previewing.
</div>

<figure>
<img src="figures/07_access_and_monitoring.svg" alt="Access path and monitoring loop">
<figcaption>Figure 3. (A) Access path for every page, record and field. (B) The monitoring loop that runs fairness checks and drift triggers after each pipeline run (§4.4, §6.3).</figcaption>
</figure>

## DPDP Act 2023 mapping

| DPDP obligation | Prototype control |
|---|---|
| Lawful processing for employment, s.7(i) | Processing register records the purpose and legal basis per category; no consent banner is needed for employment use |
| Purpose limitation and data minimisation, s.4 / s.8(7) | Per-role categories; decision bundles carry features, not raw documents; PII masked at the quality gate |
| Accuracy, s.8(3) | Schema, provenance, conflict and master-version rules; quarantine instead of coercion; employee correction requests |
| Security safeguards, s.8(5) | Sign-in with hashed passwords and lockout; deny-by-default checks; sanitized logs; content hashes |
| Breach readiness, s.8(6) | Access log of who opened what (metadata only), kept ≥ 1 year in line with the DPDP Rules 2025 |
| Retention and erasure, s.8(7) | Retention per category (calendar details 180 days, interview notes 365, promotion inputs 1,095); erasure requests logged |
| Rights to information, correction and grievance, s.11-s.13 | "My Data & Rights" tab: personal-data summary, JSON download, correction / erasure / grievance requests |

<p class="evidence">Evidence: config/privacy_policy.yaml; docs/architecture/privacy_rbac_dpdp.md; tests test_access_policy.py, test_identity.py, dashboard/test_privacy_access.py. The mapping describes design intent for synthetic data. It is not a legal opinion on compliance.</p>

# <span class="tag">TASK 4 · 20%</span>Feature engineering and metadata

Shared transformations are deterministic and pinned to a release. For an observation with age *a* days:
freshness *f* = 2<sup>−a/180</sup>, weight *w* = confidence × *f*, and proficiency = Σ(*w* × level) / Σ*w*
(null if Σ*w* = 0). Unknown evidence stays null; it is never imputed as zero.

| Feature (grain) | Source | Formula / meaning |
|---|---|---|
| Proficiency, confidence, freshness (employee × skill) | Approved, visible evidence | Weighted mean as above; evidence IDs, source and timestamps kept |
| Resolved target (journey × skill) | Selected JD + role matrix + approved additions | max(formal target, approved additional target); pending additions ignored |
| Gap / attainment (journey × skill) | Proficiency vs target | gap = max(0, target − proficiency); attainment = min(1, proficiency / target) |
| Promotion readiness / weighted shortfall (journey) | Targets × weights | Σ weight × (1 − attainment); coverage = known target weight / total weight |
| Transition and Week-1 delta (journey × skill) | Prior vs resolved requirement | Onboarding: formal → resolved; promotion / PoC: current role → resolved |
| Work-stack / PoC delta and urgency | Current vs target skills, deadline | Known weighted shortfall × 7 / remaining planning days |
| Capacity, weekly hours (journey × week) | Availability within start / cutoff / deadline | Complete visible weeks only; missing or partial weeks not imputed |
| Catalogue DAG and workload (module, journey) | Prerequisite graph | Unique prerequisite closure, depth, critical path, slack = capacity − workload |

<figure>
<img src="figures/03_feature_store.svg" alt="Feature store">
<figcaption>Figure 4. One authoritative feature release materialized to two backends, with a read-only audit that checks canonical rows.</figcaption>
</figure>

## Skew and leakage safeguards

| Risk | Safeguard | Evidence |
|---|---|---|
| Training-serving skew | One canonical transform and payload materialized to Parquet/DuckDB (offline) and SQLite (online); paired activation | 202 records, exact source / offline / online reconciliation |
| Future outcomes (post-training scores, promotion or PoC results) | Decision cutoff 2026-12-07 09:00 IST; a record must be effective **and** available before the cutoff | EV022 / DOC012 deferred; replay gives identical fingerprints |
| Pending or unapproved targets | Pending additions kept in a separate family; only approved additions change targets | 2 pending records isolated |
| Silent release drift | Explicit release ID for replay; ambiguous same-cutoff selection is rejected | Original → new → original reproduces the exact original reads |

## Fairness safeguards and measured parity

<div class="new">
<b>Brief:</b> show that people on rotational shifts or approved leave are not penalised. Three checks run on
every pipeline run (code in <code>src/planning/fairness.py</code>):
<ol>
<li><b>Protected fields never reach the recommender.</b> The whole planning input is searched for
<code>shift_type</code>, <code>reason_category</code> and <code>leave_type</code>: 0 found.</li>
<li><b>Counterfactual re-runs.</b> Each stored planning input is re-run with weeks 3-4 at 0 h (approved leave) and
with every week capped at 1.5 h (heavy rotation). Modules, order, hours, coverage and decision hash all stayed
identical in <b>6 of 6</b> re-runs. Capacity moves dates, never the plan.</li>
<li><b>Cohort parity</b> with the four-fifths band [0.8, 1.25] on the ratio of cohort means.</li>
</ol>
</div>

| Split | Metric | Cohort means | Ratio | Verdict |
|---|---|---|---|---|
| Shift: DAY vs ROTATIONAL | Gap coverage (decision) | 1.0 / 1.0 | 1.00 | ok |
| | Capacity-adjusted allocation = allocated / min(required, eligible) | 1.0 / 1.0 | 1.00 | ok |
| | Raw allocation after events (outcome) | 1.0 / 0.457 | 0.46 | capacity gap: manager action |
| Approved leave: no vs yes | Gap coverage | 1.0 / 1.0 | 1.00 | ok |
| | Capacity-adjusted allocation | 1.0 / 1.0 | 1.00 | ok |
| | Raw allocation after events | 0.728 / 1.0 | 0.73 | capacity gap: manager action |

**Reading the table.** The plan quality and the scheduler's use of available hours are identical across
cohorts. The raw-allocation gap is J003: the release crunch left 21 eligible hours against 46 required, and
all 21 were used. The 25-hour shortfall goes to the PoC manager as a workload signal and is never scored against
the employee. The person on approved leave (J002) still got a full allocation, just 28 days later. With
cohorts of one or two people, an out-of-band ratio is sent for human review, not called bias. In the
dashboard each person's leave flag shows as `[RESTRICTED]`: it feeds the cohort figures but is never shown
against a name.

# <span class="tag">TASK 5 · 20%</span>Recommendation, evaluation and scheduling

<figure>
<img src="figures/04_learning_decision_engine.svg" alt="Learning decision engine">
<figcaption>Figure 5. Deterministic plan generation. The output stays a draft even after independent validation.</figcaption>
</figure>

**Recommender.** Known development gaps are kept separate from unknown proficiency. For each candidate
module *m*, take its prerequisite closure *A(m)* minus modules already selected, and score it as
incremental hours / newly covered skills. Pick the minimum (ratio, effort, module ID) and repeat until no
coverable requirement is left. Taking the union of closures avoids duplicate prerequisite work, and a stable
depth-then-ID order keeps precedence. Uncovered skills are reported explicitly. The heuristic covers every
coverable requirement but does not claim a globally minimum plan.

**Evaluation spec.** Each selected module is bound to its exact approved `(module, rubric, version)`, with a
practical task, scoring criteria totalling 100 (functional correctness 40, application of concepts 30, quality
and validation 20, documentation 10), a pass mark of 80 and mandatory human sign-off. Unknown proficiency
becomes a DESIGN_REQUIRED diagnostic, not an invented module.

## Generated plans for the three cases

| Journey / gaps | Ordered modules (hours) | Total |
|---|---|---|
| J001 onboarding: Python, SQL, ERP integration (diagnostic: data engineering) | M001 Python Foundations (4) → M003 SQL Foundations (4) → M020 ERP Interface Troubleshooting (4) → M002 Applied Python (6) → M004 Advanced Enterprise SQL (6) | 24 h |
| J002 promotion: product strategy, stakeholder mgmt, AI architecture, AI governance (diagnostic: demand planning) | M022 Product Strategy and Roadmaps (6) → M023 Stakeholder Management (4) → M024 Enterprise AI Architecture (6) → M025 Responsible AI Governance (4) | 20 h |
| J003 PoC shift: RAG, LangGraph, MCP, AI evaluation (diagnostic: LLM fundamentals) | M001 (4) → M010 LLM Fundamentals (4) → M005 REST API (6) → M011 RAG Fundamentals (4) → M012 Applied RAG (6) → M013 LangGraph Foundations (4) → M015 MCP Fundamentals (4) → M014 Applied Agent Workflows (6) → M016 MCP Tool Integration (4) → M017 Agent Evaluation and Tracing (4) | 46 h |

Example rubric: **R_M012 v1.0** (J003): "Demonstrate Applied RAG Engineering using a synthetic enterprise
case", technical SME, pass 80/100, sign-off required. Scores and assessment durations stay null until an
assessment actually happens.

**Finite capacity.** Minutes are allocated to complete eligible weeks in chronological order along the
prerequisite-valid sequence, splitting a module across weeks when needed. Required = allocated + unallocated.
A known learning shortage is INFEASIBLE. If learning fits but assessment duration is unknown, the plan is UNKNOWN.

| Journey | Required h | Capacity h | Allocated h | Shortage h |
|---|---|---|---|---|
| J001 | 24 | 96 | 24 | 0 |
| J002 | 20 | 72 | 20 | 0 |
| J003 | 46 | 36 | 36 | 10 |

## Event-driven replanning

<figure>
<img src="figures/05_event_replanning.svg" alt="Event replanning">
<figcaption>Figure 6. Events use the immutable baseline and a validated capacity overlay, then commit a new draft or return the original idempotent receipt.</figcaption>
</figure>

Visibility rule: decision cutoff < event timestamp ≤ received-at ≤ as-of. Weeks that have already started are
excluded. Conservation holds: required = completed + protected outstanding + new allocation + unallocated.
The validator checks scope, conservation, capacity, precedence, rubric preservation and feasibility, and a
**TimelineDiff** records every module/week change and the movement of the completion anchor.

| Measure | J001 / EVT001 operational peak | J002 / EVT002 approved leave | J003 / EVT003 release crunch |
|---|---|---|---|
| Weekly hours in the window | 8 → 2 (14-27 Dec) | 6 → 0 (21 Dec-3 Jan) | 6 → 1.5 (14-27 Dec) |
| Eligible capacity after event (h) | 76 | 48 | 21 |
| Allocation before → after (h) | 24 → 24 | 20 → 20 | 36 → 21 |
| Shortage before → after (h) | 0 → 0 | 0 → 0 | 10 → 25 |
| Completion anchor | 21 Dec → 11 Jan (+21 days) | 28 Dec → 25 Jan (+28 days) | not reachable in horizon |
| Feasibility | UNKNOWN (assessment effort) | UNKNOWN | INFEASIBLE |

Prerequisites survive every redraft. In J003 the unallocated 25 h are the tail of the sequence (3 h of
M012, then M013, M015, M014, M016 and M017). Modules whose prerequisites are not yet allocated are marked
PREREQUISITE_LEARNING_BLOCKED rather than scheduled early. Each event creates a new DRAFT revision for
review. Replaying the same delivery returns the original receipt, so there are 0 duplicate revisions.

# <span class="tag">TASK 6 · 15%</span>Orchestration and versioning

<figure>
<img src="figures/06_review_governance.svg" alt="Review governance" style="max-height:80mm">
<figcaption>Figure 7. Plan approval lifecycle. Approval needs a scoped reviewer who isn't the creator. A rejected replacement leaves the prior approval in force.</figcaption>
</figure>

The **isolated runner** copies source, config and code into a fresh workspace outside the repository, then
runs 13 stages as subprocesses. It captures stdout, stderr, return code and duration. A failed stage stops
everything that depends on it, and each stage has a timeout. Every run creates new quality, storage and feature
release IDs, and earlier artefacts are never overwritten.

| Stage | s | Stage | s |
|---|---|---|---|
| 00 isolation | 0.26 | 07 activation | 0.17 |
| 01 ingestion | 0.28 | 08 feature audit | 0.33 |
| 02 quality | 0.37 | 09 learning planning | 2.66 |
| 03 storage | 1.63 | 10 event delivery | 0.17 |
| 04 features | 1.39 | 11 event replay | 0.11 |
| 05 offline store | 0.34 | 12 monitoring | 0.03 |
| 06 online store | 0.10 | **Total** | **7.83** |

## Versioning and lineage

| Artefact | Version contract |
|---|---|
| Source / Bronze | Registry plus dataset version; content-addressed SNAP hash; unique ingestion run |
| Quality / storage | QUALITY and STORE IDs, explicit cutoff, selected JD and rubric versions, checksums |
| Features / stores | FEAT hash over manifest and lineage; paired offline and online materialization and activation |
| Decisions | Versioned policies; canonical input, recommendation, evaluation and schedule hashes |
| Operational revisions | Immutable revision with parent, event request, review history, content hashes, receipts |
| Code / runtime | Commit ID, runtime environment export, stage report and protected evidence manifests |

**Replay and rollback.** Two independently built releases each held 202 records, and the record comparator found 0
changes across 12 families. Selecting original → new → original reproduced the exact original audit and journey
reads. Two calculations for three journeys matched all 12 input, recommendation, evaluation and schedule
fingerprints.

# <span class="tag">TASK 6 · MONITORING</span>Monitoring and continual-learning triggers

Operational monitoring counts confirmed and failed deliveries, unique revisions, repeated receipts, and UNKNOWN or
INFEASIBLE plans. In the accepted run: 6/6 deliveries confirmed, 3 unique events, 3 replayed receipts,
2 UNKNOWN, 1 INFEASIBLE, 25 hours short. In a separate malformed-message test, a JSON decode error was
logged, the listener exited non-zero and monitoring flagged the delivery failure. A later valid replay then succeeded.

## Drift and continual-learning triggers

<div class="new">
<code>src/orchestration/drift_triggers.py</code> connects the existing record-level release comparator and adds the
drift types the brief names. A trigger <b>never edits a plan</b>. It opens a review for a named owner,
who decides whether to publish a new release and replay the cases. Thresholds are in
<code>config/drift_triggers.yaml</code>.
</div>

| Trigger | Fires when | Owner → action |
|---|---|---|
| FEATURE_RELEASE_DRIFT | Records added, removed or changed between two feature releases (alert above 5%) | Data steward: confirm, activate, replay cases |
| JD_EVOLVED | The newest approved, effective JD for a target role is newer than the version a plan used | L&D + SME: rebuild targets, re-run recommendations |
| PROMOTION_BAR_CHANGED | Target levels moved for a promotion journey | Committee: re-confirm gaps; no automatic re-ranking |
| NEW_TECH_STACK | PoC briefs, KT or Week-1 notes, or a new JD, mention a tool no taxonomy skill or module covers | L&D: add the skill, commission or map a module |
| SCHEDULE_SLIPPAGE / RECURRING_SLIPPAGE | ≥ 50% of replanned journeys slip ≥ 14 days or are left short; ≥ 2 events for one employee | L&D + manager: review capacity policy and durations |
| STALE_EVIDENCE | Over 30% of skill observations are older than the 180-day freshness half-life | SME: request a fresh diagnostic |

**Results.** On the baseline run only **SCHEDULE_SLIPPAGE** fires: J001 +21 days, J002 +28 days, J003 25 h
short. The plans still use the latest approved JDs, every tool in the PoC brief and KT note (LangGraph, RAG,
MCP, Python, REST) is in the taxonomy, and 0 of 15 observations are stale. A **what-if overlay** (kept outside the four
assignment cases) adds ROLE_PM JD v1.1, which raises the AI architecture and governance bar from 3 to 4; ROLE_AI_POC
JD v1.1, which adds Kubernetes; and a phase-2 PoC brief that mentions Kubernetes, Kafka and Terraform. With the
overlay, 8 triggers fire: JD_EVOLVED for J002 and J003, PROMOTION_BAR_CHANGED for J002, 4 × NEW_TECH_STACK for
J003, plus the slippage alert. Comparing a release with an exact copy reports 0 affected records. Changing one
record reports exactly 1, in the `actions` family.

<p class="evidence">Evidence: scripts/run_fairness_drift_report.py output; tests/test_fairness_drift.py; docs/architecture/fairness_and_drift.md; dashboard page "Fairness &amp; Drift".</p>

# <span class="tag">DEMO</span>Dashboard and 5-minute walkthrough

The Streamlit dashboard reads only what a pipeline run persisted. It never re-executes decisions while
reporting, and tests confirm the database fingerprint is unchanged after every page loads.

| Page | Shows | Roles |
|---|---|---|
| Executive Overview | Readiness, data health, portfolio capacity, exceptions | L&D, committee |
| Pipeline Control Center | Run the isolated pipeline, stage report, activate a run | L&D, privacy officer |
| Data Quality | Accepted / quarantined / deferred records, rule hits, PII masking | L&D, privacy officer |
| Feature Store Explorer | Families, offline vs online parity, point-in-time reads | L&D |
| Employee Learning Planner | Gaps, ordered modules, prerequisite graph, replay check | Employee, manager, L&D, committee |
| Learning Schedule | Week-by-week allocation and checkpoints | Employee, manager, L&D |
| Dynamic Replanning | Events, before/after allocation, timeline diff (reasons masked) | Manager, L&D |
| Assessment & Governance | Rubrics, review lifecycle, approvals | Manager, L&D, SME, committee |
| Privacy & Access | Access matrix, governed records, DPDP register, rights requests, access log | All (log: privacy officer) |
| Fairness & Drift | Counterfactuals, cohort parity, drift triggers, what-if overlay | L&D, privacy officer |

**Demo script (≤ 5 min).**

1. Sign in as the L&D partner and run the pipeline: 13/13 stages.
2. Data Quality: J004 blocked, EV019-EV021 quarantined, DOC011 e-mail redacted, DOC012 deferred.
3. Learning Planner: plans for J001, J002 and J003, with prerequisite order and rubrics.
4. Dynamic Replanning: the release crunch takes J003 from 6 to 1.5 h/week, and the timeline diff and 25 h shortage appear.
5. Preview as the supply-chain manager: leave reasons show as `[RESTRICTED]`. Then sign in as EMP001: only their own data.
6. Fairness & Drift: 6/6 counterfactuals pass, then switch on the what-if overlay to show the JD and new-stack triggers.

# <span class="tag">VALIDATION</span>Testing, traceability and trade-offs

The accepted release passed a full regression of **1,567 tests** with no failures, including 851 inherited tests and
39 preserved artefact fingerprints. This revision adds **80 tests** for privacy, sign-in, fairness and
drift. They cover the access matrix, PII patterns, lockout and preview rules, counterfactual and parity logic
and every trigger type, and they run against a real pipeline run when one is available. Earlier failing tests,
which need seeded run IDs, are identical before and after the change.

| Task (weight) | Delivered | Status |
|---|---|---|
| T1 CONOPS (15%) | Three journeys plus a malformed case, personas and decision rights, run modes, metrics with measured values, must-not-do list | Demonstrated |
| T2/T3 Pipeline and quality (30%) | 27 sources, Bronze / Silver / OLAP / vector / OLTP, DQ001-DQ018, quarantine and deferral, PII incl. Aadhaar/PAN, sign-in, RBAC at page/record/field level, DPDP register, rights requests, access log | Demonstrated; enterprise SSO and encryption at rest are production work |
| T4 Features and skew/leakage (20%) | Shared offline/online features, cutoff and availability rules, pending isolation, fairness counterfactuals and cohort parity | Demonstrated; parity on tiny cohorts is indicative |
| T5 Plan, evaluation, schedule (20%) | Prerequisite-aware plans for all three cases, 19 rubric bindings, finite-capacity schedule, 3 events with versioned timeline diffs | Demonstrated; assessments specified, not executed |
| T6 Versioning, orchestration, demo (15%) | 13-stage isolated runner, version lineage and rollback, operational monitoring, 6 drift trigger types with owners | Demonstrated; triggers open reviews, no automatic retraining |

## Tool choices and trade-offs

| Decision | Why | Cost |
|---|---|---|
| Deterministic rules vs LLM | Predictable skill and capacity arithmetic, reproducible, no API keys or data leaving the machine | No natural-language reasoning over free text |
| Modular monolith vs services | Low setup, one deployable, clear contracts for later extraction | No independent scaling or failure isolation |
| SQLite (OLTP, sign-in) vs server DB | ACID and FKs in a single file, standard library, easy to reset | Single-node, local concurrency only |
| Parquet + DuckDB | Columnar, embedded SQL, offline/online parity checks are cheap | Not a distributed warehouse |
| ChromaDB + TF-IDF vs neural embeddings | Local persistent index without a model download | Lexical, not semantic, relevance |
| Greedy scheduler vs optimiser | Transparent and fast, easy to explain in review | No proof of the earliest possible completion |
| Immutable snapshots vs overwrite | Exact lineage, replay and rollback | More storage; explicit retention needed |
| YAML policy + local accounts vs IAM/SSO | Reviewable access rules and real sign-in with zero new dependencies | Shared demo password; production needs SSO and MFA |

## Limitations

- Synthetic data, four cases: fairness parity and drift thresholds are demonstrated, not statistically established.
- Identity is local accounts, not enterprise SSO. The checks sit in the dashboard and would move to the API layer in production.
- PII detection is pattern-based (email, phone, Aadhaar, PAN), so names are not detected. There is no encryption at rest, and the access log is a local append-only file.
- Assessments are specified but not run, so skill lift is a proposed metric, not a measured one.
- Free-text extraction from arbitrary transcripts or meeting notes is not automated. Briefs and KT notes are curated.
- Drift triggers raise reviews. They do not retrain or replan automatically, by design.

## References

1. Assignment I brief, AIML ZG509 Architecting AI Systems, BITS Pilani WILP.
2. Digital Personal Data Protection Act, 2023 (India), ss. 4-8 and 11-13; Digital Personal Data Protection Rules, 2025.
3. Project architecture notes: data_quality_and_privacy.md, privacy_rbac_dpdp.md, fairness_and_drift.md, storage_architecture.md, event_driven_replanning.md, learning_recommender.md, evaluation.md, learning_scheduler.md.
4. Isolated pipeline report, stage logs and release acceptance evidence for release v1.0.0-assignment1.
