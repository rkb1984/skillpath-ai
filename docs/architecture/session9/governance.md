# Governance Boundaries

| ID | Scenario | Verification gates |
| --- | --- | --- |
| INV-01 | No agent authoritative competency decisions | R10 |
| INV-02 | Governed rubric/module selections | R10 |
| INV-03 | No fabricated blocked or missing plans | R11 |
| INV-04 | Unknown effort never fabricated or zeroed | R12 |
| INV-05 | Completion not assessment PASS | R12, R15 |
| INV-06 | Validation before draft persistence | R09 |
| INV-07 | Invalid output never persisted | R09 |
| INV-08 | Infeasible approval denied | R13 |
| INV-09 | Creator self-review denied | R13 |
| INV-10 | Agent approval/rejection denied | R13 |
| INV-11 | Prior approval survives rejected replacement | R13, R14 |
| INV-12 | Latest and effective approved distinct | R14 |
| INV-13 | Currency independently checked | R14 |
| INV-14 | Equivalent duplicate no duplicate effect | R19, R23 |
| INV-15 | No historical overwrite or deletion | R06, R44 |
| INV-16 | No unsupported distinct event bypass | R32 |
| INV-17 | No assessment execution authorization | R15 |
| INV-18 | Delegated permissions cannot expand | R26, R30 |

## Architectural refinements

| ID | Refinement | ADRs |
| --- | --- | --- |
| AR-01 | Trusted principal context outside model control | ADR-S9-04 |
| AR-02 | Bind validated output and input context to persisted content | ADR-S9-05 |
| AR-03 | Distinguish definitely absent from unknown commit | ADR-S9-07 |
| AR-04 | Shared root deadlines and retry budgets | ADR-S9-08, ADR-S9-10 |
| AR-05 | Attenuate delegation privileges | ADR-S9-11, ADR-S9-14 |
| AR-06 | Purpose-specific context allowlists | ADR-S9-12, ADR-S9-17 |
| AR-07 | Commit-time mutable approval predicates | ADR-S9-16 |
| AR-08 | Separate traces, protected evidence and sensitive model context | ADR-S9-18, ADR-S9-19 |
