# ADR-049: The planner records which agents each stated setting means

## Status

Accepted

## Date

2026-10-02

## Context

ADR-047 matches section 10/12 lines to agents by name. A brief usually leaves the org design to
the planner, so the operator writes these lines before any agent name exists. "Writing and
editing → stronger model" names no agent, and "Editor →" is ambiguous when the planner calls the
CEO `managing-editor`. Passing section 10 to the planner so that names line up would let settings
shape the org, and nothing would record the intent. Matching by kind of work is the inference
ADR-047 rejected.

## Decision

- The planner, which both reads the intent and invents the roles, records a binding per stated
  setting line in its existing reply: `setting_bindings: [{line_id, agents, reason}]`. Lines are
  offered as `10.n` / `12.n`. Notes get no id. No extra call is made.
- **Bind, never create or rename.** The org comes from the rest of the brief.
- **Exact names are a guardrail.** A binding must include every agent the line names exactly (by
  slug, title, name, role or explicit group). Ids and slugs must exist, an id is bound once, and
  an empty binding gives a reason. An unsound reply is re-sampled with the reason (ADR-043 seam).
- A bound line reaches exactly its agents in the render and in the settings check. An empty
  binding fails the run with the planner's reason. An unbound line falls back to name resolution
  (ADR-047), so a planner that ignores the field is no worse than before.
- `generate` prints every line's binding and its source (planner or name).
- The settings check takes the binding as the stated contract for *which* agents. Whether their
  values landed is still read from the written files only.
- The root's planned role (`ceo`) has one definition (`planned_role`), read at plan time and at
  agent generation.
- A reference list is split unless the whole text is exactly one agent's reference. Before, a
  partial whole-text match ("CEO, writer" matching the CEO) stopped the split and silently
  dropped the writer.

## Consequences

- An operator can state settings in their own words for an org that does not exist yet. Every
  judgement the planner makes is printed, never silent.
- Binding quality depends on the planner and can only be judged on a real run.
- `CompanyConfig` gains `setting_bindings`, and `build_and_write` gains an `on_config` hook.
  Bundles from briefs with no setting lines are unchanged.

## Alternatives considered

- **Pass section 10 to the planner so that names line up:** rejected. Settings would shape the
  org, and alignment would be a coincidence of wording with nothing recording it.
- **Match by kind of work (stemming, or a fixed work vocabulary):** rejected. It is the same
  judgement, either silent or constrained to the tool's words.
- **Re-sample when a line is left unbound:** rejected. Falling back to names is no worse than
  ADR-047, and the printed source makes it visible.

## References

- `specs/031-planner-setting-bindings/spec.md`, `contracts/setting-bindings.md`
- ADR-043 (closed sets and the check seam), ADR-047 (settings land or are reported)
