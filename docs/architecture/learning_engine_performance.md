# SkillPath AI - Measured Learning Engine Performance

## 1. Experiment identity

Accepted application commit:

4f553aac98e4f8096bff3a04ece61338cd4b6862

Measurement timestamp UTC:

2026-12-05T20:01:14.142348+00:00

Benchmark JSON SHA256:

8ed80b385254ea6494f7eaa3f993e1b841e3e8f5d94c7c600258f106c5f44527

Raw observation CSV SHA256:

df121799ed481035a22cf074b90893db353325adb521693b64f0b64335acc1de

Summary CSV SHA256:

ecee2676a7a7c18e569566a02b23efb98bcd55ea1488482849687970cd3d09b5

## 2. Experimental environment

- Local Ubuntu workstation.
- Intel Core i5-12500H.
- 16 logical CPUs.
- 14 GiB reported system memory.
- Powersave CPU frequency governor.
- Python: 3.12.12 (main, Feb 12 2026, 00:42:14) [Clang 21.1.4 ]
- SQLite: 3.50.4
- Platform: Linux-7.0.0-44-generic-x86_64-with-glibc2.43
- Sequential single-process measurements.
- Warm process; operating-system cache uncontrolled.
- Garbage collection enabled.
- No concurrent production workload.

## 3. Methodology

Measured observations: 1520.
Workload groups: 52.

Standard operations use three warm-up iterations
and thirty measured observations.

Initial persistence uses two warm-up iterations
and ten measured observations per journey.

The monotonic perf_counter_ns clock records integer
nanosecond observations.

Preparation and external correctness verification
are excluded from measured operation latency.

Internal application validation remains included.

Initial persistence uses fresh database copies.
Idempotent replay measures the consumed-event path.

p50 is the statistical median.
p95 uses the nearest-rank estimator.

With ten observations, transactional p95 equals
the maximum observation.

## 4. Complete measured workload results

All latency values are in milliseconds.

| ID | Operation | Workload | N | Mean | p50 | p95 | Max | CV % |
|---|---|---|---:|---:|---:|---:|---:|---:|
| B01 | online_planning_input | J001 | 30 | 422.115 | 417.727 | 448.183 | 480.955 | 3.44 |
| B02 | offline_planning_input | J001 | 30 | 744.707 | 735.646 | 811.147 | 818.340 | 3.21 |
| B03 | recommendation | J001 | 30 | 1.406 | 1.401 | 1.487 | 1.505 | 2.55 |
| B04 | evaluation | J001 | 30 | 2.002 | 1.995 | 2.095 | 2.129 | 2.18 |
| B01 | online_planning_input | J002 | 30 | 427.401 | 425.752 | 453.123 | 459.753 | 2.71 |
| B02 | offline_planning_input | J002 | 30 | 742.193 | 740.752 | 763.925 | 764.677 | 1.42 |
| B03 | recommendation | J002 | 30 | 1.444 | 1.443 | 1.496 | 1.499 | 1.74 |
| B04 | evaluation | J002 | 30 | 2.035 | 2.047 | 2.111 | 2.111 | 2.53 |
| B01 | online_planning_input | J003 | 30 | 426.860 | 424.361 | 441.673 | 478.225 | 2.73 |
| B02 | offline_planning_input | J003 | 30 | 748.131 | 746.591 | 767.187 | 780.231 | 1.71 |
| B03 | recommendation | J003 | 30 | 1.453 | 1.443 | 1.511 | 1.615 | 2.85 |
| B04 | evaluation | J003 | 30 | 2.139 | 2.126 | 2.213 | 2.251 | 1.88 |
| B01 | online_planning_input | J004 | 30 | 232.697 | 230.241 | 241.656 | 272.191 | 3.72 |
| B02 | offline_planning_input | J004 | 30 | 243.337 | 241.612 | 251.417 | 252.165 | 1.95 |
| B03 | recommendation | J004 | 30 | 0.031 | 0.029 | 0.036 | 0.036 | 8.31 |
| B04 | evaluation | J004 | 30 | 0.060 | 0.059 | 0.065 | 0.066 | 3.83 |
| B01 | online_planning_input | J999 | 30 | 231.904 | 230.140 | 239.942 | 249.201 | 2.33 |
| B02 | offline_planning_input | J999 | 30 | 258.929 | 258.028 | 268.408 | 293.593 | 2.98 |
| B03 | recommendation | J999 | 30 | 0.031 | 0.029 | 0.035 | 0.042 | 9.03 |
| B04 | evaluation | J999 | 30 | 0.060 | 0.059 | 0.066 | 0.066 | 4.48 |
| B05 | baseline_schedule_batch | five_journeys | 30 | 40.280 | 40.188 | 41.374 | 42.104 | 1.11 |
| B06 | baseline_batch_validation | five_journeys | 30 | 20.490 | 20.461 | 20.810 | 20.886 | 0.81 |
| B07 | capacity_overlay | J001 | 30 | 0.282 | 0.279 | 0.297 | 0.321 | 3.63 |
| B08 | work_reconciliation | J001 | 30 | 0.185 | 0.183 | 0.194 | 0.197 | 2.63 |
| B09 | remaining_work_replan | J001 | 30 | 1.016 | 1.014 | 1.040 | 1.103 | 1.99 |
| B10 | independent_replan_validation | J001 | 30 | 1.575 | 1.567 | 1.615 | 1.625 | 1.23 |
| B11 | timeline_diff | J001 | 30 | 1.972 | 1.964 | 2.024 | 2.039 | 1.26 |
| B16 | integrated_operational_calculation | J001 | 30 | 5.049 | 5.050 | 5.125 | 5.181 | 0.93 |
| B07 | capacity_overlay | J002 | 30 | 0.268 | 0.267 | 0.278 | 0.310 | 3.83 |
| B08 | work_reconciliation | J002 | 30 | 0.172 | 0.168 | 0.188 | 0.265 | 10.88 |
| B09 | remaining_work_replan | J002 | 30 | 0.957 | 0.955 | 0.999 | 1.001 | 2.12 |
| B10 | independent_replan_validation | J002 | 30 | 1.444 | 1.445 | 1.479 | 1.495 | 1.38 |
| B11 | timeline_diff | J002 | 30 | 1.820 | 1.819 | 1.862 | 1.872 | 1.13 |
| B16 | integrated_operational_calculation | J002 | 30 | 4.825 | 4.767 | 5.361 | 5.450 | 3.82 |
| B07 | capacity_overlay | J003 | 30 | 0.321 | 0.320 | 0.340 | 0.361 | 3.69 |
| B08 | work_reconciliation | J003 | 30 | 0.232 | 0.230 | 0.243 | 0.246 | 2.68 |
| B09 | remaining_work_replan | J003 | 30 | 1.214 | 1.210 | 1.270 | 1.310 | 2.35 |
| B10 | independent_replan_validation | J003 | 30 | 1.961 | 1.950 | 2.001 | 2.048 | 1.29 |
| B11 | timeline_diff | J003 | 30 | 2.443 | 2.439 | 2.470 | 2.506 | 0.71 |
| B16 | integrated_operational_calculation | J003 | 30 | 6.303 | 6.230 | 6.728 | 6.767 | 2.64 |
| B12 | initial_event_persistence | J001 | 10 | 22.006 | 22.016 | 23.038 | 23.038 | 2.87 |
| B13 | idempotent_event_replay | J001 | 30 | 0.211 | 0.207 | 0.234 | 0.237 | 5.62 |
| B12 | initial_event_persistence | J002 | 10 | 20.679 | 20.828 | 22.100 | 22.100 | 5.40 |
| B13 | idempotent_event_replay | J002 | 30 | 0.209 | 0.207 | 0.227 | 0.232 | 4.37 |
| B14 | operational_revision_projection | J001 | 30 | 6.831 | 6.825 | 7.131 | 7.137 | 1.60 |
| B15 | journey_level_projection | J001 | 30 | 13.014 | 13.009 | 13.207 | 13.232 | 0.71 |
| B14 | operational_revision_projection | J002 | 30 | 6.483 | 6.480 | 6.561 | 6.605 | 0.78 |
| B15 | journey_level_projection | J002 | 30 | 8.874 | 8.834 | 9.177 | 9.232 | 1.41 |
| B14 | operational_revision_projection | J003 | 30 | 9.592 | 8.316 | 8.485 | 46.933 | 73.53 |
| B15 | journey_level_projection | J003 | 30 | 10.658 | 10.686 | 10.897 | 11.099 | 2.12 |
| B17 | integrated_baseline_pipeline | online | 30 | 1830.882 | 1832.181 | 1867.913 | 1879.345 | 1.34 |
| B17 | integrated_baseline_pipeline | offline | 30 | 2839.749 | 2839.643 | 2876.976 | 2882.890 | 0.86 |

## 5. Online versus offline retrieval

| Journey | Online p50 ms | Offline p50 ms | Online reduction |
|---|---:|---:|---:|
| J001 | 417.727 | 735.646 | 43.22% |
| J002 | 425.752 | 740.752 | 42.52% |
| J003 | 424.361 | 746.591 | 43.16% |
| J004 | 230.241 | 241.612 | 4.71% |
| J999 | 230.140 | 258.028 | 10.81% |

## 6. Integrated baseline planning

Online five-journey median: 1832.181 ms.
Offline five-journey median: 2839.643 ms.
Online median reduction: 35.48%.

Governed planning input retrieval is the largest
observed component latency in this experiment.

Separate operation medians are not an instrumented
decomposition of the complete pipeline.

## 7. Initial event persistence and replay

| Journey | Initial p50 ms | Replay p50 ms | Ratio |
|---|---:|---:|---:|
| J001 | 22.016 | 0.207 | 106.14x |
| J002 | 20.828 | 0.207 | 100.66x |

## 8. Observed tail-latency anomaly

J003 operational revision projection:

- Median: 8.316 ms.
- p95: 8.485 ms.
- Maximum: 46.933 ms.
- Coefficient of variation: 73.53%.
- Maximum observed at measured sample 22.

The original observation is retained.
The cause was not established through profiling.

## 9. Architectural recommendations

1. Reuse validated immutable planning context.
2. Prefer online retrieval for interactive workloads.
3. Investigate batch retrieval and initialization costs.
4. Retain durable event idempotency.
5. Expose cohesive deterministic operational tools.
6. Profile anomalous tail latency before production use.
7. Defer scheduler micro-optimization until required.

## 10. Independent statistical verification

All 1520 raw observations and 52 workload groups
were independently inspected.

Seven statistical metrics per workload were
recalculated, producing 364 verified values.

The uploaded CSV fingerprints match the JSON metadata.
CSV and JSON statistical summaries agree.

## 11. Interpretation boundaries

- Synthetic academic workload.
- No cold-start experiment.
- No concurrent throughput measurement.
- No memory consumption profiling.
- No production latency SLA certification.
- No scalability or asymptotic complexity certification.
- No causal attribution for the observed outlier.
- Initial persistence excludes J003 draft resolution.

Performance measurements are execution-specific.
A future run will naturally produce different timings.

The original raw samples, summary CSV, experiment JSON
and source fingerprint remain in the external evidence
directory.
