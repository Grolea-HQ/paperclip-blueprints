# Feature Specification: Budgets follow the model each agent ships on

**Feature Branch**: `032-tier-weighted-budgets`

**Created**: 2026-10-03

**Status**: Draft

**Input**: User description: "The brief put writing on the stronger model because the writing is the product, yet the writer got the smallest monthly budget and the CEO the largest. Weight per-agent budgets by the model tier each agent actually ends up on, instead of by role."

## Context

Per-agent monthly caps were weighted by role (owner 4, manager 3, engineering 2, generic 1) times
cadence. The role weight was a proxy for cost: an owner "tends to run a pricier adapter". Since
features 029 and 031, the model each agent ships on is known, and a brief can put a non-owner on the
top tier. The proxy then points the wrong way. A writer on the top tier was capped below a CEO moved
to the balanced tier.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - An agent on the stronger model gets the larger cap (Priority: P1)

**Acceptance Scenarios**:

1. **Given** two agents on the same cadence, one on the top tier and one balanced, **When** budgets
   are allocated, **Then** their shares above the floor are in the 5:3 list-price ratio.
2. **Given** a brief that moves an agent to the top tier, **When** the bundle renders, **Then** that
   agent's `budgetMonthlyCents` is higher than without the line, and the total is unchanged.
3. **Given** a default bundle (owner on the top tier, others balanced), **Then** the owner still
   receives the largest cap among agents on equal cadence.

### Edge Cases

- Adapters whose model price the tool cannot know (codex, hermes, opencode) weigh as balanced.
- No capital cap: no budgets, as before.
- The floor, governance pool, headroom reserve and too-small-pool warning are unchanged.

## Requirements *(mandatory)*

- **FR-001**: Each agent's budget weight MUST be the cost weight of the model it ships on (top 5,
  balanced 3) times its cadence weight (unchanged).
- **FR-002**: Budgets MUST be allocated after adapter preferences and planner bindings are applied.
- **FR-003**: The role weighting MUST no longer influence budgets.
- **FR-004**: The sum and floor invariants of ADR-012 MUST hold unchanged.

## Success Criteria *(mandatory)*

- **SC-001**: On the operator's brief, the agent(s) put on the stronger model receive a larger cap
  than any balanced agent on an equal or less frequent cadence.
- **SC-002**: Every existing parity baseline remains byte-identical. None states a capital cap.

## Assumptions

- The 5:3 weight is the current list-price ratio of the two Claude tiers. It is a policy constant,
  not read from this tool's own price table: that table prices what this tool calls, which is a
  separate decision (ADR-045).
