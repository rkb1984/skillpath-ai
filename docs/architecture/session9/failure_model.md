# Failure and Recovery Model

| ID | Scenario | Verification gates |
| --- | --- | --- |
| FM-01 | Malformed request | R16 |
| FM-02 | Invalid or missing release | R08, R16 |
| FM-03 | BLOCKED journey | R11 |
| FM-04 | NOT_FOUND journey | R11 |
| FM-05 | Data-quality rejection | R38 |
| FM-06 | Calculation exception | R17 |
| FM-07 | Independent validation failure | R09 |
| FM-08 | Invalid event identity or time | R32 |
| FM-09 | Crash before commit | R21 |
| FM-10 | Crash after commit before ledger completion | R21 |
| FM-11 | Workflow ledger unavailable | R18, R21 |
| FM-12 | Business repository unavailable | R21, R41 |
| FM-13 | Concurrent equivalent duplicate | R19, R23 |
| FM-14 | Conflicting request | R20 |
| FM-15 | Concurrent review or revision | R14, R23 |
| FM-16 | Provider outage/rate limit | R22, R40 |
| FM-17 | Malformed model response | R24 |
| FM-18 | MCP/A2A connection timeout | R21, R29, R30 |
| FM-19 | Budget exhaustion/cancellation | R22 |
| FM-20 | Evidence fingerprint mismatch | R04, R06, R07, R36 |

## Fault-injection groups

| ID | Scenario | Verification gates |
| --- | --- | --- |
| FI-01 | Invalid schema and unknown tool | R16 |
| FI-02 | Cross-journey scope | R16, R28 |
| FI-03 | Invalid validation result | R09 |
| FI-04 | Crash before commit | R21 |
| FI-05 | Crash after commit | R21 |
| FI-06 | Conflicting idempotency payload | R20 |
| FI-07 | Creator or agent approval | R13 |
| FI-08 | Concurrent stale approval | R14 |
| FI-09 | Malformed scripted model output | R24 |
| FI-10 | Direct and indirect injection | R28 |
| FI-11 | Delegation scope exceeded | R26, R30 |
| FI-12 | Unauthorized MCP request | R29 |
| FI-13 | Protocol timeout uncertain result | R21, R29, R30 |
| FI-14 | Concurrent equivalent event | R23, R32 |
| FI-15 | Provider outage and pipeline failure | R40, R41 |
