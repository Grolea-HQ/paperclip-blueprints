# ADR-047: Stated per-agent settings land or are reported

## Status

Accepted

## Date

2026-10-02

## Context

Section 10 (adapter preferences) and section 12 (run-policy overrides) state per-agent settings.
A section 10 line was read only if it contained `opus` or `sonnet`, so "→ the stronger model" or
"→ codexlocal" was skipped before matching and nothing reported it. Agent references ignored the
Paperclip `role`, so `CEO` missed a root whose slug and title said something else. The template's
own examples (`All engineers`, `CEO`) did not resolve, and its "default mapping" described adapters
the tool never emits. The only warnings came from the code that decided what to carry, so a defect
in that code silenced its own report.

## Decision

- **One reference resolver for both sections** (`renderers/agent_refs.py`). References are slug,
  title, name and role. In order: an explicit `all`/`every` group; agents named exactly (most
  specific kept); the single agent containing the reference as a whole word; otherwise ambiguous
  or no match, both reported. No stemming or synonyms: `writing` never means `writer`.
- **Section 10 has a line grammar.** A line with an arrow is a setting; one without is a note and
  is never scanned for setting words. A setting states a Claude tier (top/balanced vocabulary),
  optionally with `claudelocal`, or one adapter: `codexlocal`; `hermeslocal` with an optional
  provider/model id; `opencodelocal` with a required one. A setting naming Manifest routing,
  stating nothing recognisable, or contradicting itself is **rejected at brief validation**,
  before any paid call.
- **What the bundle can carry is decided by the importer, not by the parser.** Every registered
  built-in adapter type passes import on its type alone. The one per-type constraint is that
  `opencode_local` must have a `provider/model` model, so S12 enforces it. Hermes and OpenCode
  credentials are host configuration, as Claude's are, and no `adapter.config.env` is emitted for
  any type. `hermes_local` with no stated id emits no `adapter.config`, leaving Hermes on its
  configured default. Manifest routing is provider configuration on the instance with no carrier
  in a bundle, so it is the only rejected adapter word. `PORTABLE_ADAPTER_TYPES` and S12 grow to
  the four carried types. Basis: the importer's adapter handling as released in Paperclip
  `v2026.916.0`, read from source; not yet confirmed by a live import.
- **A settings-coverage check reads the written bundle** (`validators/settings_coverage.py`).
  Agent identity and values come from `.paperclip.yaml` and the AGENTS.md frontmatter, never from
  `CompanyConfig` or the render-time resolution. The check shares only the resolver, because which
  agent a line names is the contract.
- **It is loud.** `no-agent`, `ambiguous` and `mismatch` findings make `generate` exit 1, after the
  bundle is written and kept for inspection. `note` and `overridden` findings only warn. Findings
  carry a section and a severity, so a later kind of stated setting can join as warn-only.

## Consequences

- An operator's stated model, adapter or cap either appears in `.paperclip.yaml` or the run fails
  and names the line.
- A reference contained in exactly one agent now resolves. A run-policy line such as `analyst`
  against a lone `senior-analyst` used to warn and now applies. This is deliberate: the operator
  writes the brief before slugs exist.
- Hermes and OpenCode become per-agent settings the brief can state. Whether a given instance
  has Hermes installed, or serves a given provider/model id, remains the operator's environment.
  It fails at agent-run time, not at import, as Claude model availability does (ADR-017).
- A brief naming Manifest routing in an arrow line no longer validates. The fix is to make it a
  note (drop the arrow) or set the routing on the instance after import.
- Briefs without section 10/12 lines produce byte-identical bundles. The shipped example briefs'
  lines resolve to the values they already produced.
- The check runs on any bundle directory carrying these keys, which is the first piece a
  check-any-bundle mode would need.

## Alternatives considered

- **Stemming or synonym matching for role groups:** rejected. A misfire silently moves an agent's
  model or caps, and nothing downstream can tell a wrong match from a right one.
- **Reverse containment without uniqueness:** rejected. `editor` would fan out to a copy editor and
  a CEO titled "Managing Editor".
- **Reporting uncarriable settings after generation:** rejected. It is knowable from the brief
  alone, so finding out after a paid run wastes the run.
- **Rejecting Hermes and OpenCode as needing env (ADR-017's v0.1 position):** rejected. The
  importer requires no env for either, so the rejection would narrow what the tool supports
  without the bundle being any less importable.
- **An independent matcher in the check:** rejected. Two definitions of "names" would disagree on
  legitimate edge cases. Independence is kept where defects live, in values and identities read
  from files, and corruption tests show the check catches a wrong rendered value.

## References

- `specs/029-stated-settings-land/spec.md`, `contracts/` (agent references, line grammar,
  settings coverage)
- ADR-017 (portable adapter types; amended by this ADR), ADR-034 (run-policy overrides), ADR-045 (bundle-facing model
  ids)
