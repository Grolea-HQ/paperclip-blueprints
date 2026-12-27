---
name: paperclip-blueprint
description: Generates an importable Paperclip company bundle (agents, skills, projects, tasks, routines, governance files) from a structured Markdown company brief, with no API key. Use when the user wants to create, generate or scaffold a Paperclip company, org or agent team, turn a company brief into a bundle, draft or write a company brief from the current project's files, documents or conversation, validate or inspect a brief, or check a generated bundle against the brief's operating canon.
compatibility: Requires Python 3.11+ and uv (or Python with pydantic, jinja2, ruamel.yaml and tzdata installed). Subagents are used when available.
---

# Paperclip blueprint

Turns a company brief into a Paperclip company bundle. You write the content of each stage;
`scripts/bp.py` renders every prompt, checks every answer and renders and validates the bundle.

## First: a brief, or a bundle?

Do only what the user asked for.

- **They asked for a brief** ("create a brief", "draft", "write", "interview me"): do step 1
  below and **stop**. Deliver the brief, say what is still open, and ask whether to generate the
  bundle. Do not run `init`. Naming this skill or Paperclip is not a request for a bundle.
- **They asked for a company or bundle and gave a finished brief file:** do all the steps.
- **They asked for a company or bundle without a brief:** do step 1, show the brief, and **end
  your turn**. Go on only after the user replies that the brief is right. Their first message is
  not that confirmation, because they had not seen the brief yet.

## Rules that hold throughout

- **Never compute what the script computes.** Slugs, cron expressions, budgets, model ids,
  YAML and file layout come from `bp.py`. Do not write or edit bundle files by hand, and do
  not "fix" a rejected answer by editing files under the workspace's `accepted/`.
- **One writer per job, with fresh context.** Each job's prompt file is complete on its own.
  The writer reads that file and nothing else from this run, so one file's wording cannot
  leak into another.
- **Pass prompts by file, never by paraphrase.** A prompt may carry the brief's operating
  canon (section 11) verbatim. Summarising it into a message drops the procedure it encodes.
- **A rejection is information, not an obstacle.** Never weaken, skip or work around a check.
  After three rejections of one job, or three rejected renders, stop and show the user.

## Setup

Requirements: Python 3.11+ and [uv](https://docs.astral.sh/uv/). No API key, no network
after uv has fetched the four packages once.

All commands below are run as:

```bash
uv run --script <skill-dir>/scripts/bp.py <command> ...
```

where `<skill-dir>` is the directory holding this file. If `uv` is not available, run
`python3 -m pip install pydantic jinja2 ruamel.yaml tzdata` once and use
`python3 <skill-dir>/scripts/bp.py` instead. Where packages cannot be installed (no network
access to PyPI), the skill cannot run: say so and stop.

Stage commands print one JSON document. Exit code 0 is success, 1 means the input is
unusable, 2 means rejected with attempts left, 3 means rejected with none left.

## Generate a bundle

Copy this checklist and work through it in order.

```
- [ ] 1. Brief: have a brief file the user wrote or has confirmed; `init` accepts it
- [ ] 2. Identity: accepted
- [ ] 3. Org plan: accepted
- [ ] 4. Per-file content: every soul, agent, skill, project, task accepted
- [ ] 5. Goals and operations: accepted
- [ ] 6. Render: bundle written, warnings and settings shown to the user
```

### 1. Brief

The user does not choose a mode; go by what they gave you.

- **A brief file:** use it as it is.
- **No brief, but a project with material in it** (a repository, project knowledge, documents
  or a long conversation): draft the whole brief from that material, following
  `references/brief-from-context.md`. The user corrects one draft.
- **No brief, and only a few notes or a description:** build the brief with them in
  conversation, following `references/brief-interview.md`.

Both end with a saved brief file and your turn ending, so the user can confirm or correct it
before `init`. Never pass off your own assumptions
about the company as the user's: whatever no source states is shown as a proposal or asked.

`references/brief-template.md` is the format;
`references/example-brief-indie-game-studio.md` and
`references/example-brief-research-digest.md` show finished briefs. Section 11 holds the
operating canon: rubrics, tables and procedures the generated files must encode.

```bash
bp.py init --brief <brief.md> --work <workdir>          # add --single-agent for one agent
```

Pick a new, empty `<workdir>` outside the output directory. If `init` fails, show the user
the errors and fix the brief with them; do not guess at missing fields. Show any `warnings`.

### 2–5. Write the content

Repeat until `jobs` reports `"render_ready": true`:

```bash
bp.py jobs --work <workdir>
```

For **every** job with `"status": "ready"`, have one writer produce its answer, then check it:

```bash
bp.py accept <job> --work <workdir>
```

**Writers.** With subagents available, start one subagent per ready job, in parallel, each
with exactly this instruction and nothing more:

> Read the file `<prompt_file>` and follow it exactly. Write your answer to the file it names.
> Reply with only the word `done`.

Without subagents, write each answer yourself: read the job's `prompt_file`, write the JSON
object to its `response_file`, and treat each job as if you had not seen the others.

Jobs become ready in stage order: `identity`, then `org`, then the per-file jobs
(`soul:<agent>`, then `agent:<agent>`; `skill:<slug>`, `project:<slug>`, `task:<slug>`),
then `goals`, then `operations`. After `identity` is accepted, `bp.py preview --work
<workdir>` prints COMPANY.md; offer it to the user before the larger stages.

**When `accept` exits 2,** the answer was rejected and the job's prompt file now states the
errors. Give that same prompt file to a new writer and accept again. **When it exits 3,**
stop and show the user the errors.

### 6. Render

```bash
bp.py render --work <workdir> --output <bundle-dir>     # --force to overwrite
```

- **Exit 0:** the bundle is written, with a zip for Paperclip's web import beside it
  (`import_zip`). Show the user `warnings`, `bindings` and `settings`
  in full; they are advisory findings the user has to judge.
- **Exit 2:** validation failed and nothing was written to `<bundle-dir>`; the rejected
  files are in `<bundle-dir>-failed/` for inspection only. For each job under `redo`, run
  `bp.py reopen <job> --work <workdir> --reason "<its violations>"`, have it written again,
  accept it, and render again. For anything under `unattributed`, read
  `references/validator-codes.md`.
- **Exit 1 with a `settings` failure:** a setting the brief states did not land. The bundle
  is written for inspection. Show the findings; the fix is usually in the brief's section 10
  or 12 wording, or in the org plan's `setting_bindings` (`reopen org`).
- **Exit 3:** stop and show the user the last violations.

Finish by telling the user where the bundle and its `import_zip` are, how many files it has,
and every warning. To import, they upload that zip on Paperclip's import page as a new company,
or run `paperclipai company import <bundle-dir> --target new`. Tell them the web import starts
agents and routines paused, while the terminal import starts routines active. If they edit the bundle, the zip
is out of date; `zip -r` in a terminal makes a readable one, a file manager's compress may not.
A bundle that passes validation has been checked against the bundle format, not against a
running Paperclip instance; importing it is the user's step.

## Other commands

| Need | Command |
|---|---|
| Check a brief without generating | `bp.py validate --brief <brief.md> [--json]` |
| See how a brief was read, section by section | `bp.py inspect --brief <brief.md> [--json]` |
| Check a rendered bundle for the section 11 canon | `bp.py check-canon --brief <brief.md> --bundle <bundle-dir> [--json]` |
| Replace one accepted answer | `bp.py reopen <job> --work <workdir> [--reason "..."]` |
| One job's prompt | `bp.py prompt <job> --work <workdir>` |

`check-canon` reports whether each canon term appears in the bundle. It does not judge
whether the canon landed as usable procedure; say so when you report its result.

## References

- `references/brief-template.md` — the brief format. Read when the user has no brief.
- `references/brief-from-context.md` — drafting a brief from project files or a conversation.
- `references/brief-interview.md` — building a brief by asking, when there is little material.
- `references/validator-codes.md` — every validator code, what it means and which job owns
  the fix. Read when `render` reports a violation you cannot attribute.
- `references/platform-notes.md` — current Paperclip import behaviour and skill-authoring
  rules this skill was built against, with versions and links. Read when the user asks what
  happens on import or which Paperclip version this targets.
- `references/cli-parity.md` — how each `blueprints` CLI command maps to this skill. Read
  when the user knows the CLI and asks for an option by name.
