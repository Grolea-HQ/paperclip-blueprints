# ADR-052: Platform behaviour a bundle cannot control is reported, not encoded

## Status

Accepted.

## Date

2026-12-09

## Context

The bundle shape was last checked against Paperclip on 2026-08-18. Release notes and docs through
v2026.1207.0 (2026-12-08) leave the import format as it was, but change behaviour around it:
imports switch heartbeats off, and the web import (not the terminal one) starts agents and
routines paused; agents on adapters without known
prices are blocked once a budget is set; an @-mention no longer starts a run; agent-created task
trees are one level deep; and an agent ends its work through finish/block actions. None of this is
a bundle field, and none can be observed from inside this repo.

## Decision

- The emitted `.paperclip.yaml` is unchanged. No runner key is emitted: the instance default
  applies. The bundle-facing model ids in `config.py` are unchanged and stay recorded as
  unverified against a live instance (ADR-045).
- `renderers/platform_claims.py` reports three things through the existing `warn` sink:
  an agent on a provider-routed adapter that carries a budget; a heartbeat the brief states as on,
  which an import does not carry; and generated prose that states one of the three superseded
  behaviours as fact.
- These are advisories and never enter `validate_bundle`. Each describes a running instance; a
  check that cannot see its subject may not block a write.
- The prose check reads clauses, skips negated ones, and names only behaviour the platform
  documents. No pattern may match text a template emits unconditionally; a test renders a bundle
  and holds that line.

## Consequences

- An operator sees, at generation time, the settings and sentences most likely to mislead after
  import. The skill surfaces the same lines from `render`.
- A prose claim worded outside the pattern set is not caught.
- Emitted model ids may trail the platform default. That is visible in the bundle and is the
  operator's to override in section 10 or 12.
- The findings are dated. When Paperclip changes again the patterns need a reader, not a re-run.

## Alternatives considered

- **Emit the newer default model id:** rejected; not verifiable from here, and the operator chose
  to keep it.
- **Emit an explicit runner setting:** rejected; it would pin a choice the instance owns.
- **Make the prose claims a blocking validator:** rejected; a heuristic over generated prose that
  blocks a write must be clearable by regeneration every time, which this cannot promise.
- **Add the rules to the generator prompts:** deferred; it changes every generated bundle and
  belongs with a graded regeneration.

## References

- https://github.com/paperclipai/paperclip/releases (v2026.1005.0, v2026.1023.0, v2026.1106.0,
  v2026.1117.0, v2026.1207.0)
- https://docs.paperclip.ing (read 2026-12-09)
- `skill/paperclip-blueprint/references/platform-notes.md`, `tests/test_platform_claims.py`
- ADR-007, ADR-017, ADR-044, ADR-045
