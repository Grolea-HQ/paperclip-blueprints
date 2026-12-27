# Validator codes

Every check `bp.py render` runs before a bundle is written, what a violation means, and which
job's answer to replace. `render` attributes most violations itself (its `redo` field); this
file is for the ones it lists under `unattributed`, and for explaining a violation to the user.

A violation line always starts with its code, for example
`S7: OPERATIONS.md anti-drift checks do not cover '...'`.

## Contents

- [How to act on a violation](#how-to-act-on-a-violation)
- [Schema shape: S1–S18](#schema-shape-s1s18)
- [Integrity: I1–I16](#integrity-i1i16)
- [Governance delivery: V-gov, V-idle](#governance-delivery-v-gov-v-idle)
- [Checks at accept](#checks-at-accept)
- [Findings that are not violations](#findings-that-are-not-violations)

## How to act on a violation

1. Find the owning job in the tables below.
2. `bp.py reopen <job> --work <workdir> --reason "<the violation line>"`.
3. Have the job written again from its prompt file (it now states the violation), `accept`
   it, and `render` again.

"Driver" in the owner column means the value is computed by code, not written. A driver
violation is a defect in the tool or an inconsistent brief, never something to write around:
show it to the user. `render` never lists a driver code under `redo`, whatever file the
violation names.

## Schema shape: S1–S18

| Code | Rule | Owner |
|---|---|---|
| S1 | `.paperclip.yaml` declares `schema: paperclip/v1` | Driver |
| S2 | COMPANY.md and every AGENTS.md, SKILL.md, PROJECT.md, TASK.md declares `schema: agentcompanies/v1` | Driver |
| S3 | Required frontmatter keys are present (agent `slug`, `reportsTo`, `skills`; task `project`, `assignee`; project `owner`) | Driver |
| S4 | AGENTS.md has `## Mandate`, `## Decision rights`, `## Escalation`; SOUL.md has `## What I believe in` | Driver (the headings come from the template) |
| S5 | COMPANY.md keeps at least 2 "we are not" entries and at least 2 constraints | `identity` |
| S6 | Every SOUL.md includes an idle-state belief (the word "idle" must appear) | `soul:<slug>` |
| S7 | OPERATIONS.md has its required sections, and its anti-drift checks repeat at least one distinctive word of every constraint and every "we are not" entry | `operations` for an uncovered entry; Driver for a missing section |
| S8 | PROJECT-INVENTORY.md has one starter block per project and empty completed/in-flight tables | Driver; if the block count is too high, look for a `### ` line inside a `project:<slug>` answer |
| S9 | Body-only files (SOUL.md, HEARTBEAT.md, TOOLS.md, README.md, OPERATIONS.md, PROJECT-INVENTORY.md, LICENSE.txt) do not contain the text `schema: agentcompanies/v1` or `schema: paperclip/v1` anywhere | The job whose text landed in the named file; remove the literal string |
| S10 | Every `budgetMonthlyCents` is a non-negative integer | Driver |
| S11 | OPERATIONS.md states that the human Board is the sole approver | `operations` (its `approval_merge_rules`) |
| S12 | Each agent's adapter is an importable type and carries no `env`; `opencode_local` has a provider/model id | Driver; check the brief's section 10 |
| S13 | No AGENTS.md, SOUL.md, HEARTBEAT.md or TOOLS.md contains `## File system`, `Company root`, `Own memory` or `memory/<date>` | The job that wrote the named file; `operations` if the text sits in an AGENTS.md idle-state, board-gate or critical-rules section |
| S14 | `.paperclip.yaml` sets `company.requireBoardApprovalForNewAgents: true` | Driver |
| S15 | Every recurring task has a `routines.<slug>` block and every routine block has a recurring task | Driver |
| S16 | Every emitted `runPolicy.heartbeatEnabled` is a boolean | Driver; check the brief's section 12 |
| S17 | Every frontmatter and `.paperclip.yaml` value reads the same through Paperclip's import reader as through a YAML parser (no single-quoted scalar, no inline list of bare items) | Driver |
| S18 | Each agent's concurrent-run limit is also written under `runtime.heartbeat`, where Paperclip's import reads it | Driver |

## Integrity: I1–I16

| Code | Rule | Owner |
|---|---|---|
| I1 | Exactly one agent has no manager | `org` |
| I2 | Every `reports_to` names an agent in the plan | `org` |
| I3 | The reporting graph has no cycle | `org` |
| I4 | No manager has more than 7 direct reports | `org` |
| I5 | Skill slugs are unique; every skill an agent lists has a SKILL.md (built-in skills need none); every SKILL.md is listed by an agent | `org` |
| I6 | Every task names an existing project and an existing assignee | `org` |
| I7 | Every project owner is an agent in the plan | `org` |
| I8 | Every handoff names an agent in the plan | `agent:<slug>` named in the message |
| I9 | `.paperclip.yaml` agent, project and sidebar maps match the directories | Driver |
| I10 | The file set is exactly the expected one: nothing missing, nothing extra | Driver |
| I11 | Per-agent budgets sum to no more than the brief's capital cap | Driver |
| I12 | Each project slug equals the platform's slug of its name | Driver (normalised at accept) |
| I13 | No agent name or title uses the human founder or board role | `org` |
| I14 | The goal hierarchy has one root, resolvable parents and owners that are agents | `goals` |
| I15 | No agent name or title collides with a built-in Paperclip agent | `org` |
| I16 | In a bundle that emits no routine, neither OPERATIONS.md nor any AGENTS.md contains `scheduled run`, `routine run`, `routine schedule`, `routine-driven`, `recurring cadence`, `on a schedule` or `cron` | `operations`, or the named `agent:<slug>` when OPERATIONS.md is clean |

For I16: the idle-state protocol is written once in `operations` and copied into every
agent's AGENTS.md. When OPERATIONS.md carries the claim, `render` lists every copy under
`operations` alone. If the work really should recur, the fix is in `org` instead: give the
task a `recurrence`.

## Governance delivery: V-gov, V-idle

| Code | Rule | Owner |
|---|---|---|
| V-gov | Every AGENTS.md carries the idle-state protocol; the CEO's AGENTS.md carries its governance sections | `operations` when the CEO lacks `## Board-gate and approval` (empty `approval_merge_rules`) or `## Critical rules` (empty `critical_rules`); otherwise Driver. Never the agent job |
| V-idle | The idle-state protocol never tells an agent to leave an issue `in_progress` as a liveness or continuation marker | `operations` (its `idle_state_protocol`) |

V-idle reads clause by clause; a clause ends at `.`, `;`, `:`, a line break or a spaced
dash. A clause that mentions `in_progress` (also "in progress") together with "leave", "keep",
"liveness", "continuation", "alive", "stay open" or "kept open" must also contain a negation
("never", "not", "n't", "rather than", "instead of", "avoid", "without", "no longer"). "Never leave an issue in_progress as a
liveness marker" passes; "keep the issue in_progress so the next run continues" fails.

## Checks at accept

These reject a single answer before render, with a message that names the fix.

| Check | Job | What is rejected |
|---|---|---|
| JSON and model shape | every job | Not JSON, a missing or mistyped field, a field rule of the model (for example a soul with no idle-state belief) |
| Plan cross-references | `org` | No root or more than one; a dangling manager, owner, assignee or project; more than 7 direct reports; an unknown or self `depends_on`; duplicate slugs; a cycle; a slug that is not lowercase-hyphenated |
| Setting bindings | `org` | A `setting_bindings` entry naming an unknown line id or agent slug, or omitting an agent the brief's line names exactly |
| Handoff targets | `agent:<slug>` | A `receives_from` or `hands_to` entry whose `agent` is not another agent in the plan. A near miss is rejected, never corrected to the nearest slug |
| Schedule claims with no routine | `operations` | When no task recurs: a scheduled-trigger claim in `idle_state_protocol`, `routine_slots`, `phase_model` or `reporting_cadence`. A claim in any other field surfaces at render as I16 |
| Goal assignments | `goals` | A number of assignments different from the number of goals, or an owner that is neither an agent slug nor `company` |

## Findings that are not violations

`render` also returns three lists that never block the write. Show them to the user in full.

- `warnings`: advisory findings, for example a budget pool too small for the org, two
  routines firing at the same minute, a canon term found in no file, or a stated cadence
  that cron cannot express exactly.
  Three of them describe platform behaviour rather than the bundle: an agent on a
  provider-routed adapter that carries a budget, a heartbeat the brief states as on, and a
  sentence in a generated file that states superseded platform behaviour as fact (an @-mention
  starting a run, a task tree deeper than parent and child, status set by request). For the
  last, offer to reopen the job that wrote the named file; see
  [platform-notes.md](platform-notes.md).
- `bindings`: which agents each section 10 or 12 line of the brief was applied to, and how
  that was decided.
- `settings`: a stated setting that did not land in the written bundle. A `fail` entry makes
  `render` exit 1 even though the bundle is on disk.
