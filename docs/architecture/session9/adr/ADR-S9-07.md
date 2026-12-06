# ADR-S9-07 — Idempotency and reconciliation

Status: DESIGN_ACCEPTED

## Decision

Scoped stable keys; distinguish absent, committed, conflict, unknown

## Alternatives

Blind retry

## Trade-offs and reconsideration

Reconciliation complexity; revisit unsupported side effects

## Requirements

FR-07, FR-08, FR-09, FR-20, NFR-03, NFR-04

## Refinements

- AR-03: Distinguish definitely absent from unknown commit
