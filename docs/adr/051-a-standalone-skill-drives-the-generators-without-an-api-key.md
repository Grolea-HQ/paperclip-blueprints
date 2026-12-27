# ADR-051: A standalone skill drives the generators without an API key

## Status

Accepted.

## Date

2026-12-09

## Context

Every generator takes an `LLMClient` and calls `complete_json`. That made an Anthropic API key
the only way to produce a bundle, although the content could equally be written by the Claude
session an operator is already in. A skill that restated the prompts, the contract checks or the
wiring in its own words would be a second generator that drifts from the first.

## Decision

- `skill/paperclip-blueprint/` is an Agent Skill. Claude writes each stage's content; the
  existing generators, renderers and validators do everything else. No API call is made.
- `scripts/bp.py` drives the generators through the transport seam `LLMClient` already has. A
  **capturing** transport raises with the exact system prompt, user prompt and schema the
  generator built; that text is written to a prompt file. A **replay** transport hands the
  generator the answer found on disk, once. If the generator asks for a second sample, the answer
  was rejected, and the feedback `complete_json` appended is what the writer is shown.
- So prompts, schema validation, contract checks (bindings, closed-set handoff targets, slug
  normalisation) and section 11 canon threading are the generators' own code on both paths.
  `generators/client.py` and the CLI are unchanged.
- Work is a job graph on disk (`identity` → `org` → per-file jobs → `goals` → `operations`).
  Each job is written by a subagent with fresh context that reads its prompt from a file.
  Re-sampling becomes a visible loop: at most three attempts per job and per render, after which
  the job is `exhausted` and a person decides.
- `render` runs the same validators as the CLI, writes only when all pass, and otherwise dumps
  the files to `<output>-failed/` and names the jobs that own each violation.
- The skill is the recommended way to use the project; the CLI remains for unattended runs. The
  README and the brief template lead with the skill.
- The skill also drafts a brief, by interview or from a project's own material. A drafted field is
  recorded as stated, proposed or open in a separate file, so no source note reaches the agents,
  and nothing is generated before the user confirms the brief.
- `scripts/build_skill.py` copies `src/paperclip_blueprints` (minus `cli.py`) into the built
  skill and checks the skill-authoring rules. The vendored tree is never committed or hand-edited.
  The build writes a folder to copy into a skills directory and a deterministic zip for upload.

## Consequences

- For the same accepted answers the skill's bundle is byte-identical to the CLI's; a test holds
  that, and another holds that the prompts sent are the pipeline's own.
- Three things differ on purpose. A goal assignment with the wrong count or an unknown owner is
  rejected rather than falling back to the root agent. Re-accepting `identity` or `org` discards
  the answers written from the old one. `--model`, `--verbose`, the cost summary and bounded
  fan-out have no equivalent; `references/cli-parity.md` lists every option.
- The schema is shown to the writer as text; nothing constrains the answer at sampling time. The
  post-parse checks ADR-043 insisted on are what hold the contract.
- `bp.py` restates the per-generator wiring of `renderers/bundle.py`. A new generator argument
  must be added in both; the prompt-parity test fails when they disagree.
- Which model writes which file is the session's choice, not a constant in `config.py`.

## Alternatives considered

- **Prompts restated inside SKILL.md:** rejected; a second copy of every prompt and no contract
  checks.
- **A `--transport file` mode on the CLI:** rejected; it changes the CLI and still needs a driver
  to sequence jobs.
- **Vendoring only renderers and validators:** rejected; the generators hold the prompts and the
  checks, which are the parts that must not be copied by hand.
- **Committing the vendored package:** rejected; two trees that must be equal, kept equal by
  review.

## References

- `skill/paperclip-blueprint/`, `scripts/build_skill.py`, `tests/test_skill_bp.py`,
  `tests/test_build_skill.py`
- ADR-014, ADR-043 (the `check` seam), ADR-037 (canon channel)
- https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices (read 2026-12-09)
