# ADR-054: The concurrent-run limit is written where the importer reads it

## Status

Accepted. Amends ADR-034.

## Date

2026-12-27

## Context

ADR-034 emits each agent's turn cap and concurrent-run limit as a `runPolicy` block in
`.paperclip.yaml`. Paperclip's company import does not read that block, so an imported agent
gets the platform default of 20 concurrent runs whatever the bundle states. The importer does
read each agent's `runtime` block into the agent's runtime configuration, and keeps
`runtime.heartbeat.maxConcurrentRuns` as written (v2026.1214.0 and v2026.1221.0; it forces
`runtime.heartbeat.enabled` to false).

## Decision

- Each agent that has a `runPolicy` also gets `runtime.heartbeat.maxConcurrentRuns`, holding the
  same number.
- `runPolicy` is unchanged and remains the record of the stated policy.
- **S18** fails a bundle whose two values differ or whose `runtime` value is missing.
- The turn cap is not carried. On the platform it is a setting of one adapter
  (`adapter.config.maxTurnsPerRun` on `claude_local`), and an import into v2026.1214.0 dropped it.
- `heartbeatEnabled` is not carried: the importer disables every imported heartbeat.

## Consequences

- An imported agent has the concurrent-run limit the bundle states.
- Every `.paperclip.yaml` gains three lines per agent.
- The limit is written twice; S18 is what keeps the two from drifting.
- The turn cap is still set by hand after import.

## Alternatives considered

- **Move the limit out of `runPolicy`:** rejected; `runPolicy` has a consumer outside the import.
- **Carry the turn cap in `adapter.config`:** rejected; the import dropped it, and it would apply
  to one adapter type only.

## References

- `templates/paperclip_yaml.j2`, `validators/schema_shape.py`
- ADR-034, ADR-053, `docs/platform-compatibility.md`
