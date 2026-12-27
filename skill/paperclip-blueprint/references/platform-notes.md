# Platform notes

What this skill was checked against: Paperclip on 2026-12-27, the skill-authoring guidance on
2026-12-09. Both platforms move; a date here is when the page was read, not a guarantee about today.

## Paperclip

Checked against the release notes up to **v2026.1221.0** (published 2026-12-22,
https://github.com/paperclipai/paperclip/releases) and the official docs at
https://docs.paperclip.ing (undated).

**What a bundle is.** A directory with `.paperclip.yaml` (`schema: paperclip/v1`), `COMPANY.md`
and per-entity Markdown files (`schema: agentcompanies/v1`), imported through the company
import (https://docs.paperclip.ing/guides/power/export-import/).

**What import carries.** Company name and description, the hiring-approval setting, agents
(identity, role, title, reporting line, instruction files, adapter, per-agent budget),
projects, skills, tasks, routines and their schedule triggers. It does not carry secrets,
machine paths, approvals or history (same page).

**What import does not carry, and what follows from it.**

- The identity body of `COMPANY.md` (north star, "we are not", constraints, goals) is not
  imported, and there is no `OPERATIONS.md` object. Governance therefore reaches agents
  through each agent's own instruction files, which is why every AGENTS.md repeats the
  idle-state protocol and the CEO's carries the board gate.
- The web import offers "Start imported agents and routines paused", ticked by default; the user
  activates them afterwards. `paperclipai company import` has no such option in v2026.1214.0 or
  v2026.1221.0 and does not ask for it, so its agents are not paused and its routines are active
  and run on their schedule. Recommend the web import to anyone who wants to review first.
- Scheduled heartbeats are **disabled** on either route (export-import page). A heartbeat
  setting stated in the brief does not survive import.
- Since v2026.1106.0, an imported Claude, Codex or OpenCode agent runs on the platform's
  native runner unless its configuration says otherwise. The native runner does not apply a
  per-run turn cap (https://docs.paperclip.ing/reference/adapters/claude-code/). Bundles from
  this skill leave the runner choice to the platform.
- Budget policies block usage on a model the instance has no price for (v2026.1023.0). Claude
  models are all priced since v2026.1214.0; an agent on another provider's model may still be
  blocked while it has a budget.

**How to import a bundle from this skill.** `paperclipai company import <bundle-dir> --target
new --dry-run` previews what would be created without applying it; run it again without
`--dry-run` to import. The command line takes an unpacked folder. The web import takes a
`.zip`. The docs warn against zips made by other tools (export-import page); what v2026.1214.0
actually refuses is a zip with data descriptors, which Finder's Compress writes. `render` writes
`<bundle-dir>.zip` in a form it reads; after editing a bundle, remake it in a terminal with
`zip -r <name>.zip <bundle-dir>`.

**Run-time behaviour that generated text must not contradict.**

- Mentioning an agent with `@` does not start a run (v2026.1005.0). Work reaches an agent
  through an assigned task or a routine.
- A task tree created by agents stops at parent and child (v2026.1117.0).
- Routines are the mechanism for scheduled work; the docs recommend leaving the heartbeat
  timer off (https://docs.paperclip.ing/guides/projects-workflow/routines/).

**Verified by import.** On 2026-12-27 two bundles were imported into a v2026.1214.0 instance and
compared with their files: names, reporting lines, models, budgets, instruction files, skill
lists, project leads, tasks and routine schedules all matched. The import warns once for each
built-in skill an agent lists ("not present in the package"); those are attached from the
instance's own catalog. Each agent's concurrent-run limit arrives (it is written
under `runtime.heartbeat`, which the importer reads). The turn cap does not: set it on each agent
after import. v2026.1221.0 has not been imported into;
its import reader is unchanged.

## Agent Skills

Built to Anthropic's skill-authoring guidance as read on 2026-12-09.

| Rule | Source |
|---|---|
| Frontmatter limited to `name`, `description`, `compatibility` so the same folder loads in Claude Code and uploads to claude.ai | https://code.claude.com/docs/en/skills |
| `name` is lowercase-hyphenated, at most 64 characters, and equals the folder name | https://agentskills.io/specification |
| Description states what the skill does and when to use it, in third person | https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices |
| SKILL.md body under 500 lines; reference files one level deep, each named with when to read it | same page |
| Deterministic work lives in a script that is non-interactive, prints JSON and uses distinct exit codes | https://agentskills.io/skill-creation/using-scripts.md |
| Inline script dependencies run through `uv run`, with a plain Python fallback because uv is a separate install | same page |
| Subagents are optional: claude.ai has none, so each job can also be written inline | https://github.com/anthropics/skills (skill-creator) |
| A zip for claude.ai holds the skill folder at its root | https://support.claude.com/en/articles/12512198-creating-custom-skills (updated 2026-10-30) |
