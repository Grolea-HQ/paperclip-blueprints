# Paperclip Blueprints

[![MIT License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Built for Paperclip](https://img.shields.io/badge/built%20for-Paperclip-7b3fe4)](https://github.com/paperclipai/paperclip)

Turn a company brief into a complete, importable **Paperclip company bundle**: a directory of files conforming to the `paperclip/v1` and `agentcompanies/v1` schemas.

There are two ways to run it. Both use the same prompts, checks, renderer and validators.

| | **Claude skill** (recommended) | CLI |
|---|---|---|
| Runs in | A Claude session | A terminal or script |
| Anthropic API key | Not needed | Required |
| Uses | Your Claude plan's usage | API credits, roughly $1–3 per bundle |
| Brief | Yours, or Claude drafts it with you | You write it |
| Best for | Most uses | Unattended runs |

> 📖 **Background:** [How to use Paperclip Blueprints](https://www.grolea.com/insights/how-to-use-paperclip-blueprints), a walkthrough of writing a brief and generating a bundle.

## Quickstart: the Claude skill

**In the Claude app or on claude.ai,** download [paperclip-blueprint.zip](https://github.com/Grolea-HQ/paperclip-blueprints/releases/latest/download/paperclip-blueprint.zip) from the latest release and upload it under Settings → Capabilities → Skills. Code execution must be on, with network access that allows installing packages from PyPI. The skill does not run in the Claude API's skills container, which has no network access.

**In Claude Code,** you need [uv](https://docs.astral.sh/uv/) (or Python 3.11+ with pip). Build the skill and install it for every project:

```bash
git clone https://github.com/Grolea-HQ/paperclip-blueprints.git
cd paperclip-blueprints
uv sync
uv run python scripts/build_skill.py
mkdir -p ~/.claude/skills
ln -s "$PWD/dist/paperclip-blueprint" ~/.claude/skills/paperclip-blueprint
```

Then ask for what you want in plain words. There are no commands to learn:

| You have | Ask |
|---|---|
| A brief file | "Generate a Paperclip company from `my-brief.md`." |
| A project with documents, or a long conversation | "Draft a Paperclip company brief from this project. The company should handle our content publishing." |
| Only an idea | "Interview me to build a Paperclip company brief." |
| A finished bundle | "Does this bundle still carry the rules from section 11 of my brief?" |

In Claude Code, `/paperclip-blueprint` followed by your request always loads the skill.

Claude writes each file's content in your session, and this repo's code renders and validates the bundle. When Claude drafts the brief from a project, you also get a list of where each answer came from, and it asks you for what it could not find. Nothing is generated until you confirm the brief.

**What it needs.** The built skill is self-contained apart from four Python packages, which `uv` fetches on the first run. Without `uv`, run `pip install pydantic jinja2 ruamel.yaml tzdata` once. Each [release](https://github.com/Grolea-HQ/paperclip-blueprints/releases) carries the zip that `scripts/build_skill.py` builds, which also lands at `dist/paperclip-blueprint.zip`.

Every CLI option and its skill equivalent is listed in [cli-parity.md](skill/paperclip-blueprint/references/cli-parity.md). The design is recorded in [ADR-051](docs/adr/051-a-standalone-skill-drives-the-generators-without-an-api-key.md).

## Import the bundle into Paperclip

Each bundle is written with a zip beside it, `<bundle-dir>.zip`. Import it into a **new** company:

- **In the browser:** upload the zip on Paperclip's import page.
- **In a terminal:** preview first, then import.

  ```bash
  paperclipai company import <bundle-dir> --target new --dry-run
  paperclipai company import <bundle-dir> --target new
  ```

Good to know:

- If you edit the bundle, remake the zip with `zip -r my-company.zip <bundle-dir>`. Don't use Finder's Compress: it writes a kind of zip that Paperclip's importer refuses (checked against v2026.1214.0).
- **The browser import starts agents and routines paused** (the option is ticked by default). Activate them when you have reviewed the company.
- **The terminal import has no pause option** (checked against v2026.1214.0 and v2026.1221.0): routines are active straight away and run on their schedule. Agents show as paused at first, while Paperclip checks their setup. Use the browser if you want to look first.
- Each project's owner is imported as its lead, and each agent arrives with the skills its `AGENTS.md` lists.
- Importing over an existing company uses Paperclip's default collision strategy, which duplicates agents and projects with a `-2` suffix.

## What this does

Give it a brief describing a company's identity, north star, goals, and constraints. It produces a directory tree matching Paperclip's import format:

- `.paperclip.yaml` (runtime config: sidebar, per-agent adapter/model/budget, per-agent run-policy caps, the board-approval company setting, and routines for scheduled work)
- `COMPANY.md` (Identity, We are, We are not, Constraints, Goals, North star)
- `README.md` (auto-generated overview with mermaid org chart)
- `OPERATIONS.md` (operator-facing operating manual — phase model, idle-state protocol, approval rules, anti-drift; **human docs**, not read by agents)
- `PROJECT-INVENTORY.md` (starter projects, in-flight + completed tables)
- `agents/<slug>/` per agent: `AGENTS.md`, `SOUL.md`, `HEARTBEAT.md`, `TOOLS.md`
- `projects/<slug>/PROJECT.md` per starter project
- `tasks/<slug>/TASK.md` per starter task (a scheduled task is flagged `recurring` and gets a matching routine)
- `skills/<slug>/SKILL.md` per shared skill
- `LICENSE.txt`

**How governance reaches agents.** An imported company is database-backed — there is no company-root filesystem for agents to read. So the constitution and rules each agent enforces are folded into its `AGENTS.md` (the carrier the import surfaces to the agent), the board-approval gate ships as a `.paperclip.yaml` company setting, and schedule-driven work becomes routines. `OPERATIONS.md` stays as the operator's readable operating manual, not an agent-facing file.

**Per-agent run-policy caps.** Each agent gets a turn cap and a concurrent-run limit derived from its role, recorded in its `runPolicy` block in `.paperclip.yaml`. Section 12 of the brief overrides them per agent, including turning a heartbeat off. Paperclip's import applies the concurrent-run limit. It does not apply the turn cap (checked against v2026.1214.0), so set that on each agent after import.

**Stated settings.** Section 10 puts named agents on another model tier or adapter. After generation, every section 10 and 12 line is checked against the written `.paperclip.yaml`, and a setting that did not land is reported as a failure. Each agent's monthly budget is sized within your capital cap from the model it runs on and how often it works.

**Routine scheduling.** A cadence carries every schedule day the brief states — a named weekday, a day of the month, a set of months — and those reach the emitted schedule. Clock times are not stated in the brief, so each routine's time of day is derived deterministically from its task slug; the same brief always produces the same schedule. Routines landing on the same trigger, and consumers scheduled at or before a task they depend on, are reported as warnings for you to judge; neither blocks generation.

**Routine timezone.** Section 9 of the brief takes an optional IANA timezone (e.g. `Europe/Helsinki`); every routine is scheduled in it. Leave it blank for UTC. Because routine times are spread across the working day, binding your zone is what makes that window your hours rather than UTC's. A zone name the database does not recognise stops the run before any generation happens, so a typo costs nothing.

## Operating canon (section 11)

Section 11 of the brief is for the rules your agents should actually follow — procedures, rubrics, thresholds, domain decision rules. It is the one input with no other carrier, so it is threaded **whole and unmodified** into every generator that writes procedure (skills, agent mandates, tasks, projects), with an instruction to **encode it into procedure rather than summarise it**.

Because it is encoded rather than paraphrased, an offhand aside written there comes back as procedure too. Write it as canon or leave it out.

After the bundle is rendered, each canon item is checked for reach and the run prints one line per item that fell short:

| Verdict | Meaning |
|---|---|
| carried | the item appears in two or more generated files — no output |
| thin | it appears in exactly one file, which is named so you can judge it |
| missing | it appears in no generated file at all |
| coverage unknown | the item is named by a sentence rather than a phrase, so it cannot be searched for |

These are **advisory** — they never block generation, and they report *reach*, never quality. Whether a rubric landed as usable procedure is a judgement only you can make by reading the bundle.

The check finds canon items by their markdown marking, so how you mark section 11 determines what can be verified. `examples/input-template.md` documents the convention.

## Why this exists

Setting up a Paperclip company manually involves:

- Writing strong identity content (Identity, We are, We are not, Constraints) — hard, requires synthesis. The tool does this from a brief.
- Designing the org chart with reasonable span-of-control and clear escalation paths — easy to get wrong. The tool applies canonical use-case patterns (solo dev shop, content ops, etc.) or freeform plans.

## Status

**v0.1 complete.** Generated bundles have been verified to import into a running Paperclip — see
[platform compatibility](docs/platform-compatibility.md) for what was verified, against which
platform revision, and how far that reaches. The claim is dated and it expires.

## Using the CLI

The CLI runs the whole pipeline unattended and calls the Anthropic API itself.

```bash
git clone https://github.com/Grolea-HQ/paperclip-blueprints.git
cd paperclip-blueprints
uv sync
export ANTHROPIC_API_KEY=sk-ant-...

# Write the brief (see examples/example-brief-*.md for finished ones)
cp examples/input-template.md examples/my-company-brief.md

# Check it, then generate
uv run blueprints validate --input examples/my-company-brief.md
uv run blueprints generate --input examples/my-company-brief.md --output examples/generated-companies/my-company/

# Re-check operating-canon coverage at any time (no API key, no generation)
uv run blueprints check-canon --input examples/my-company-brief.md --bundle examples/generated-companies/my-company/
```

`blueprints generate` refuses a non-empty `--output` directory unless you pass `--force`, which replaces it and never merges two generations. [SETUP.md](SETUP.md) covers every command.

**Cost.** A bundle costs roughly **$1–3 in Anthropic API credits** and takes **3–8 minutes**, depending on company complexity. The tool prints a cost summary after each run. These are API credits, not a Claude subscription.

## Comparing two bundles

```bash
uv run python scripts/compare_bundles.py --brief <brief.md> --left <bundle> --right <bundle>
```

This reports entities, settings, text volume and canon coverage side by side, for example for a CLI bundle and a skill bundle made from the same brief. It does not judge quality. Either side can also be a single `COMPANY.md` from `preview`.

## Examples

The `examples/` directory contains:

- `input-template.md` — the blank brief template. Fill it in yourself, or let the skill do it with you.
- `example-brief-research-digest.md` — a worked example for a research newsletter company.
- `example-brief-indie-game-studio.md` — a worked example for an indie game studio.

Both worked examples show the level of detail that produces coherent bundles. Use them as references when writing your own brief.

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) for package management
- For the skill: Claude Code, or claude.ai with code execution
- For the CLI: an Anthropic API key (`ANTHROPIC_API_KEY`)
- A Paperclip instance to import the generated bundle into

## Tech stack

- Python 3.11+, Typer (CLI), Pydantic v2 (validation), Jinja2 (templating), ruamel.yaml (YAML round-trips)
- Anthropic SDK, used by the CLI only. The models it calls are set in `src/paperclip_blueprints/config.py`

## Project layout

```
README.md                    # This file
SETUP.md                     # Installation + daily usage
CONTRIBUTING.md              # How to contribute
CONTEXT.md                   # Domain glossary + conventions
LICENSE                      # MIT
skill/
└── paperclip-blueprint/     # The Claude skill: SKILL.md, references, driver script
scripts/
├── build_skill.py           # Builds dist/paperclip-blueprint/ and its zip
└── compare_bundles.py       # Compares two bundles made from one brief
examples/
├── input-template.md        # Canonical input format (mirrors COMPANY.md structure)
├── example-brief-*.md       # Finished briefs
└── generated-companies/     # Generated bundles (gitignored)
docs/
├── adr/                     # Architecture Decision Records
└── platform-compatibility.md
src/paperclip_blueprints/
├── cli.py                   # The blueprints CLI
├── models/                  # Pydantic schemas
├── prompts/                 # System prompts as .md files
├── generators/              # One per content type; the CLI's Anthropic API client
├── templates/               # Jinja2 templates for pure-template files
├── renderers/               # Pydantic → Markdown rendering
├── patterns/                # Canonical use-case patterns (solo-dev-shop, content-ops, etc.)
└── validators/              # Schema validation for paperclip/v1 and agentcompanies/v1
tests/                       # pytest suite
```

## Philosophy

- **Output bundle matches Paperclip's import format precisely.** Structural fidelity is enforced by validators on every generation.
- **Goal-as-outcome rule.** Goals in the input are persistent outcomes, not one-off tasks. The brief is checked for this before anything is generated.
- **Patterns come from Paperclip's community guides.** Identity structure, "we are" / "we are not" framing, span-of-control discipline. The tool's value is automating their application, not inventing the patterns.

## License

MIT. See LICENSE.

## Acknowledgments

- [Paperclip](https://paperclip.ing) — autonomous company management platform

Built by [Grolea Oy](https://grolea.com). Encodes patterns from Paperclip's community guides, refined through real deployment experience.
