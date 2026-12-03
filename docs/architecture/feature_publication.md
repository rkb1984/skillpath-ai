# Session 6.6 — consolidated feature publication

Publication contract 1.0.0 consumes all four existing preview adapters using one
explicit storage release ID. No competency, target, journey or planning formula
is reimplemented. Repeated reads are acceptable for this small prototype;
lineage comparisons and embedded-feature equality checks guard against mixing
outputs, but are not a distributed snapshot transaction. The source release
must remain immutable during the build.

## Release contract

`python -m src.features.publication_cli build --release-id "$STORAGE_RELEASE_ID"`
creates `outputs/features/releases/FEAT_<64 hex digits>/`. Each family is a JSON
array sorted by its primary key. Tuples are normalized to arrays. `registry.json`
contains family source checkpoint, primary key, permitted use, top-level field
types and nullability, decision-context pointer and definition-document pointer.
Type codes are s (string), n (finite number), i (integer), b (boolean), a (array),
o (object). Arrays and objects are not recursively schema-validated; existing
transformation contracts and selected cross-family checks remain authoritative.
Read the four linked architecture documents for formulas, units, field meaning,
source dependencies, point-in-time rules and null handling. The release itself
provides the decision context for every row, so it is not repeated in every key.

| Family | Grain within release | Baseline rows |
|---|---|---:|
| competency | employee × skill | 80 |
| targets | journey × skill | 18 |
| target_summaries | journey | 3 |
| journey_features | journey × skill | 20 |
| journey_contexts | journey | 3 |
| capacity | journey | 3 |
| weekly_capacity | journey × week start | 30 |
| modules | selected active module | 25 |
| actions | journey × skill | 14 |
| workloads | journey | 3 |
| pending | requirement | 2 |
| blocked | journey | 1 |

The 202 rows include projections and nested repeated lineage; they are not 202
independent observations. Weekly rows are a lossless projection of full buckets,
not partial weeks. The 312 enterprise visible hours remain manifest metadata.
Controls are published separately; they are not training inputs or approvals.

## Identity, integrity and publication

Canonical JSON uses sorted keys, UTF-8, compact separators, no NaN/Infinity,
and a trailing newline. SHA-256 hashes cover exact bytes of the 12 family files,
registry and validation report. The release identity hashes the canonical
manifest body (metadata, counts and file hashes, excluding the ID itself).
The metadata includes all four feature versions, publication version, Bronze,
Silver and storage lineage, cutoff, half-life, default weight and event policy.
No wall-clock timestamp or local path participates in identity. Publication
uses a temporary directory under the destination root then same-filesystem
rename; failures clean the temporary directory. Existing identical releases
are verified, not overwritten. Verify recomputes identity, file inventory,
checksums, registry, counts and selected semantic checks. It fails closed on
mismatch. This is logical immutability, not filesystem write protection,
cryptographic signing, fsync-based crash durability or hostile-writer security.
A corrupted published release is never silently repaired.

## Reconciliation and governance

Cross-family joins verify journey coverage and employee identity, competency
values and evidence lineage unchanged, embedded targets and summaries equal,
active development/assessment actions consistent, pending requirements not
merged, blocked journeys excluded, visible evidence/availability timestamps,
weekly projection and cumulative capacity, and reference prerequisite ordering,
workload/slack/utilization arithmetic. These checks supplement, not replace,
upstream transformation tests. No event backlog is consumed, no competency
is adjusted by capacity, no schedule or employment decision is published.
Unknown proficiency and capacity remain null. Assessment hours are not imputed.

## Scope boundary and limitations

Session 7 will materialize offline/online stores and test retrieval parity.
No feature-store parity, serving latency, production access control, full nested
schema enforcement, calibrated fairness, independent approval history or full
historical replay is claimed here. Existing prototype catalog, capacity,
reference workload and physical source integrity limitations remain. JSON is
an exchange format for this small dataset; it is not an optimized feature store.
