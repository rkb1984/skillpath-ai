# Concept of Operations

Extend the deterministic learning planning engine with governed workflow orchestration and agent-assisted interaction.

Operating modes: batch, structured on-demand, event-driven, agent-assisted and historical replay.

Personas: employee, planner, L&D reviewer, manager, platform administrator, AI agent and narrowly scoped workflow service. Agents interpret intent and request permitted operations; deterministic services calculate; independent validators verify; authorized humans review; transactional services enforce and commit permitted transitions. Validated drafts may be persisted before review.

| Journey | Expected historical scenario |
| --- | --- |
| J001 | Approved V4, event-aligned, 24 hours allocated |
| J002 | Rejected V2; approved V1 remains effective but outdated |
| J003 | Pending V2, infeasible, 25 hours unallocated |
| J004 | BLOCKED |
| J999 | NOT_FOUND |

Assessment execution and employment decisions are outside scope. Structured deterministic workflows must remain usable without an LLM when their required dependencies are available.
