# ADR-053: A bundle is written in the YAML Paperclip's importer reads

## Status

Accepted.

## Date

2026-12-27

## Context

Paperclip's company import does not use a general YAML parser. Its reader accepts a subset and
does not reject the rest: a single-quoted scalar keeps its quotes, and an inline list of bare
items (`skills: [a, b]`) is read as one string. It takes a project's lead from `.paperclip.yaml`,
not from the `owner` in PROJECT.md. Bundles written as ordinary YAML therefore imported without
error but with quote marks in multi-word names, no skills attached to agents, no sidebar order
and no project leads. No validator saw it, because every validator read the files with a YAML
parser.

## Decision

- A quoted scalar is written double-quoted, as a token that is both a JSON string and a YAML
  scalar. Every item of an inline list is quoted the same way. `.paperclip.yaml`'s sidebar lists
  are written as JSON arrays.
- A string YAML would read as a number or date is quoted, as before.
- Each project's `.paperclip.yaml` entry carries `leadAgentSlug`, the project's owner.
- **S17** models the importer's reader and compares it, value by value, with a YAML parser over
  every file the importer parses. Any difference blocks the write. It is the first validator that
  reads a bundle the way its consumer does.
- The reader model follows the importer as released in v2026.1214.0 (unchanged in v2026.1221.0).
  It is dated, like the findings of ADR-052: when the importer's reader changes, the model needs
  a person who reads the new release.
- `runPolicy` is unchanged. The importer does not read it (ADR-034 scoped it to the emit side),
  and the README now says so.

## Consequences

- Names, titles and descriptions import as written. Agents arrive with the skills they list, and
  projects with a lead.
- Every frontmatter block and every `.paperclip.yaml` changes in quoting, so bundles are not
  byte-identical to those generated before this change.
- A value outside the importer's subset can no longer be emitted without S17 failing the bundle.
- S17 cannot see what the importer does with a value it read correctly. A live import stays the
  only test of that (ADR-042).

## Alternatives considered

- **Block lists for skills:** rejected. The importer reads them, but inline JSON arrays keep the
  file shape and are equally readable by both parsers.
- **A test without a validator:** rejected. Names and descriptions are generated text, so the
  values that could fall outside the subset are not known when the suite runs.
- **Report as an advisory:** rejected. Unlike the platform behaviour of ADR-052, this is a
  property of the written files and is decidable from them.

## References

- `renderers/frontmatter.py`, `validators/import_reader.py`, `tests/test_import_reader.py`
- ADR-002 (bundle format), ADR-007 (source hierarchy), ADR-013 (import fidelity), ADR-034,
  ADR-042 (live import is the oracle), ADR-052
- `docs/platform-compatibility.md`
