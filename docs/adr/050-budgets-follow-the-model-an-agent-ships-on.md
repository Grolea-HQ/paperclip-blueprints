# ADR-050: Budgets follow the model an agent ships on

## Status

Accepted. Amends ADR-012.

## Date

2026-10-03

## Context

ADR-012 weighted per-agent caps by role bucket (owner 4, manager 3, engineering 2, generic 1). Its
stated rationale was cost: an owner "tends to run a pricier adapter". ADR-047 and ADR-049 let a
brief, and the planner on its behalf, put any agent on any tier. On a real brief that put writing
on the stronger model ("the writing is the product"), the writer received the smallest cap and the
CEO the largest. The role proxy pointed opposite to the cost it stood for.

## Decision

- An agent's budget weight is the **cost weight of the model it actually ships on** times its
  cadence weight. Top tier weighs 5, balanced 3: the list-price ratio of the two Claude tiers for
  input and output alike. Adapters whose price this tool cannot know (codex, hermes, opencode) weigh
  as balanced.
- Budgets are allocated after adapter preferences and planner bindings, so a stated tier moves the
  cap with it.
- Role no longer weighs. Pool, floor, remainder and the too-small warning are unchanged.
- The weights are policy constants, not read from the tool's own price table. That table prices
  what this tool calls (ADR-045), which is a separate authority.

## Consequences

- A brief's tier choice is now also a budget choice, with no separate setting to keep in step.
- Managers and generic workers on the same tier and cadence now receive equal caps. Before, a
  manager received three times a generic worker.
- When list prices change, `COST_WEIGHT` must be revisited by hand. Nothing detects drift.

## Alternatives considered

- **Parse stated priorities from prose ("the writing is the product"):** rejected. An inferred
  priority cannot be checked against anything.
- **Keep role weight and multiply by tier:** rejected. It double-counts the owner, whose role weight
  was itself a stand-in for its tier.
- **Read the weights from the tool's price table:** rejected. It would couple the bundle's budgets
  to what this tool calls (ADR-045).

## References

- ADR-012 (budget allocation), ADR-045, ADR-047, ADR-049
- `specs/032-tier-weighted-budgets/spec.md`, `contracts/budget-weighting.md`
