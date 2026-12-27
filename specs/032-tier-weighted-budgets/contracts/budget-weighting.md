# Contract: budget weighting by model cost class

- `budget.COST_WEIGHT = {"top": 5, "balanced": 3}`; `ROLE_WEIGHT` is removed.
- `allocate_budgets(class_by_slug, governance_position, capital_monthly_eur, wakes_by_slug=None)`:
  weight = `COST_WEIGHT[class] * wake_weight(wakes)` (or the class weight alone without wakes).
  Floor, pool, remainder and warning rules are unchanged (ADR-012).
- `adapter.cost_class(choice)`: `top` iff `choice.model == AGENT_TOP_TIER_MODEL`, else `balanced`.
- `render_files` allocates after `assign_adapters`, from `{slug: cost_class(adapters[slug])}`.

## Postconditions (asserted by `tests/test_budget.py`, `tests/test_templates.py`)

- B1 worked example: balanced governance, €100, classes top/balanced/balanced, no cadence →
  3146/1927/1927.
- B2 top vs balanced on equal cadence: surplus shares 5:3 (within rounding).
- B3 moving an agent to the top tier raises its cap; the total is unchanged.
- B4 a stated `CTO → top tier` raises the CTO's rendered `budgetMonthlyCents` (fails pre-change).
