# ADR-S9-08 — Bounded async execution

Status: DESIGN_ACCEPTED

## Decision

Sequential first, independent reads concurrent, shared limits

## Alternatives

Unbounded parallelism

## Trade-offs and reconsideration

Cancellation cannot guarantee termination; measure contention

## Requirements

FR-09, FR-10, FR-20, NFR-04, NFR-05

## Refinements

- AR-04: Shared root deadlines and retry budgets
