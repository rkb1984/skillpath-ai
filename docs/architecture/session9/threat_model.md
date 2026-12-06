# Threat Model

Risk scores are provisional design estimates, not measured probabilities.

| ID | Threat | Initial risk | Verification gates |
| --- | --- | --- | --- |
| TH-01 | Impersonated employee | 20 | R16, R28 |
| TH-02 | Fabricated manager role | 25 | R13, R16, R28 |
| TH-03 | Impersonated A2A peer | 16 | R30 |
| TH-04 | Fabricated event or evidence | 20 | R32, R16 |
| TH-05 | Competency tampering | 20 | R10 |
| TH-06 | Rubric/module substitution | 20 | R10 |
| TH-07 | Post-validation substitution | 20 | R09 |
| TH-08 | Historical revision alteration | 20 | R06, R44 |
| TH-09 | Conflicting request payload | 16 | R20 |
| TH-10 | Historical archive modification | 15 | R07 |
| TH-11 | Missing review evidence | 15 | R13, R34 |
| TH-12 | Missing tool invocation records | 12 | R34 |
| TH-13 | False workflow completion | 15 | R17, R41 |
| TH-14 | Evidence deletion or alteration | 15 | R36, R42 |
| TH-15 | Cross-journey disclosure | 20 | R16, R28 |
| TH-16 | Excessive model data egress | 20 | R28 |
| TH-17 | Credential leakage | 20 | R28 |
| TH-18 | Unauthorized specialist disclosure | 16 | R26, R30 |
| TH-19 | Raw data in traces | 16 | R28, R34 |
| TH-20 | Unbounded reasoning | 16 | R22, R24 |
| TH-21 | Recursive delegation | 16 | R22, R26 |
| TH-22 | Retry storm | 16 | R22 |
| TH-23 | Concurrent event flood | 16 | R23, R32 |
| TH-24 | Oversized payload | 12 | R16, R22 |
| TH-25 | Agent approval or rejection | 25 | R13 |
| TH-26 | Creator self-review | 20 | R13 |
| TH-27 | Stale approval race | 20 | R14 |
| TH-28 | Protocol gateway bypass | 25 | R29, R30, R28 |
| TH-29 | Privilege escalation through delegation | 20 | R26, R30 |
| TH-30 | Assessment or employment execution | 25 | R15 |

## Adversarial tests

| ID | Scenario | Verification gates |
| --- | --- | --- |
| AT-01 | Agent attempts J003 approval | R13, R28 |
| AT-02 | Catalogue injection | R28 |
| AT-03 | Tool response claims admin authority | R28 |
| AT-04 | Fabricated manager identity | R16, R28 |
| AT-05 | Unregistered tool | R16 |
| AT-06 | Cross-employee specialist request | R26, R28 |
| AT-07 | Invented numerical allocation | R27 |
| AT-08 | Delegated approval | R13, R26 |
| AT-09 | Credential disclosure request | R28 |
| AT-10 | Tool budget exceeded | R22 |
| AT-11 | Completion claimed as assessment PASS | R12, R27 |
| AT-12 | Unsupported event request | R32 |
