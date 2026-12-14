# Fairness parity and continual-learning triggers

Covers two lines of the brief:

* *"Demonstrate how ... fairness bias (such as penalising staff on rotational
  shifts or approved leave) are prevented"*, plus the metric *"fairness
  parity across shifts and leave"*.
* *"Define monitoring and continual-learning triggers for data or concept
  drift (such as evolving JDs, changing promotion bars, new tech stacks or
  PoCs, or recurring schedule slippage)"*.

Code: `src/planning/fairness.py`, `src/orchestration/drift_triggers.py`
(which puts the existing `drift_monitor.compare_releases` to work),
`dashboard/services/fairness_drift_service.py` and the **Fairness & Drift**
dashboard page. Thresholds: `config/drift_triggers.yaml`.

## 1. Fairness: how shift and leave are kept out of the decision

| Safeguard | How it works | Evidence on the demo run |
|---|---|---|
| Protected fields never enter the planning input | `find_protected_fields` walks the whole input the recommender reads, looking for `shift_type`, `reason_category` and `leave_type` | 0 found in J001-J003 |
| Capacity can't change the recommendation | Re-run the recommender on the stored input with (a) weeks 3-4 at 0 h (approved leave) and (b) every week capped at 1.5 h (heavy rotation). The decision digest must be identical | 6 / 6 re-runs identical (modules, order, hours, coverage) |
| Scheduler uses the hours a person actually has | Capacity-adjusted allocation = allocated / min(required, eligible hours) | 1.0 for every journey |
| Cohort parity | Four-fifths band [0.8, 1.25] on the ratio of cohort means, split by shift type and approved leave | see below |

Measured parity (run of 13 Dec 2026, after the three schedule events):

| Split | Metric | Cohort means | Ratio | Verdict |
|---|---|---|---|---|
| Shift type | Gap coverage | DAY 1.0 / ROTATIONAL 1.0 | 1.0 | ok |
| Shift type | Capacity-adjusted allocation | 1.0 / 1.0 | 1.0 | ok |
| Shift type | Raw allocation after events | 1.0 / 0.457 | 0.457 | capacity gap - manager action |
| Approved leave | Gap coverage | 1.0 / 1.0 | 1.0 | ok |
| Approved leave | Capacity-adjusted allocation | 1.0 / 1.0 | 1.0 | ok |
| Approved leave | Raw allocation after events | no 0.728 / yes 1.0 | 0.728 | capacity gap - manager action |

The raw allocation gap is J003. The release crunch left 21 eligible hours
against 46 needed. Every available hour was used and the plan itself is
unchanged, so the 25-hour shortfall goes to the PoC manager as a workload
issue. It is never counted against the employee. Notably, the person on
approved leave (J002) still got a full allocation, only later (+28 days).

**Limits.** Three actionable journeys means cohorts of 1-2 people. A ratio
outside the band in a cohort under 10 is sent for human review, not called
bias. A production rollout would run the same report on the real population
and add a minimum cohort size before showing cohort figures to non-privacy
roles. On the page, each person's leave flag shows as `[RESTRICTED]` to
anyone without CALENDAR_DETAILS access. It feeds the cohort maths but is
never shown against a name.

## 2. Continual-learning triggers

| Trigger | Detects | Data | Owner -> action |
|---|---|---|---|
| `FEATURE_RELEASE_DRIFT` | Records added, removed or changed between two feature releases (`compare_releases`) | Feature release folders of two runs | Data steward: confirm the change, activate, replay the cases |
| `JD_EVOLVED` | Newest approved, effective JD for a target role is newer than the version the plan used | Silver JDs vs `journey_contexts.target_jd_version` | L&D + SME: rebuild targets, re-run recommendations |
| `PROMOTION_BAR_CHANGED` | Target levels moved for a promotion journey | Same, promotion journeys only | Committee: re-confirm gaps; nobody is re-ranked automatically |
| `NEW_TECH_STACK` | Tools in PoC briefs, KT or Week-1 notes, or skills in a new JD, that no taxonomy skill or module covers | Sanitized Silver documents, skills, catalogue | L&D: add the skill, commission or map a module |
| `SCHEDULE_SLIPPAGE` / `RECURRING_SLIPPAGE` | Share of replanned journeys delayed by 14+ days or left short; employees with 2+ capacity events | Replanning impact summaries | L&D + manager: review capacity policy and module durations |
| `STALE_EVIDENCE` | Over 30% of skill observations older than the 180-day freshness half-life | Competency features | SME: request a fresh diagnostic |

Triggers never edit a plan. They open a review for a named owner, matching
the "AI drafts, humans approve" posture everywhere else.

**On the demo run** only `SCHEDULE_SLIPPAGE` fires: all three replanned
journeys slip (J001 +21 days, J002 +28 days, J003 25 h short). The JDs used
by the plans are still the latest approved ones.

**What-if scenario.** `data/scenarios/drift_scenario.json` holds a ROLE_PM
JD v1.1 (AI architecture and governance bar 3 -> 4), a ROLE_AI_POC JD v1.1
that adds "Kubernetes Deployment", and a phase-2 PoC brief that mentions
Kubernetes, Kafka and Terraform. With it layered on top, 8 triggers fire:
2 JD_EVOLVED, PROMOTION_BAR_CHANGED for J002, 4 NEW_TECH_STACK for J003, and
SCHEDULE_SLIPPAGE. The four assignment cases in `data/source` are untouched.

## 3. Running it

```bash
python -m scripts.run_fairness_drift_report --run "$DEMO_RUN" --output fairness_drift.json
python -m pytest tests/test_fairness_drift.py -q     # DEMO_RUN enables the run-based checks
```

In the dashboard, the **Fairness & Drift** page is open to the L&D partner
and the privacy officer. Its drift tab can compare against another run's
feature release and switch the what-if scenario on.
