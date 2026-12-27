# CLI parity

How each `blueprints` command and option maps to this skill. `bp.py` stands for
`uv run --script <skill-dir>/scripts/bp.py`.

## Commands

| CLI | Skill | Notes |
|---|---|---|
| `blueprints generate --input B --output D` | `bp.py init --brief B --work W`, then the `jobs` / `accept` loop, then `bp.py render --work W --output D` | Same prompts, same checks, same renderer and validators. The content is written per job instead of returned by a model call. |
| `blueprints validate --input B` | `bp.py validate --brief B` | Same verdict and exit code. |
| `blueprints inspect --input B` | `bp.py inspect --brief B` | Same section listing and exit code. |
| `blueprints check-canon --input B --bundle D` | `bp.py check-canon --brief B --bundle D` | Same extraction and coverage; advisory, exit 0 for any completed scan. |
| `blueprints preview --input B [--output F]` | `bp.py init`, accept `identity`, then `bp.py preview --work W [--output F]` | Renders COMPANY.md from the accepted identity. |

## Options

| CLI option | Skill | Notes |
|---|---|---|
| `generate --single-agent` | `init --single-agent` | Chosen when the workspace is created, because it decides which jobs exist. |
| `generate --force` | `render --force` | Overwrites a non-empty output directory. `init --force` separately restarts a workspace. |
| `generate --output` | `render --output` | The directory is the bundle root; no slug subdirectory is added. |
| `validate --json`, `inspect --json`, `check-canon --json` | same flag | The emitted document is byte-identical to the CLI's. |
| `preview --output` | `preview --output` | |
| `--input` | `--brief` | Renamed: `bp.py` reads other inputs too (answers, bundles). |

## Behaviour carried over

| CLI behaviour | Skill |
|---|---|
| A rejected bundle is written to `<output>-failed/` with `VALIDATION-ERRORS.txt`; nothing reaches `<output>` | Same, from `render`. |
| `<output>.zip` for Paperclip's web import, beside the bundle; an existing one is replaced only with `--force` | Same; `render` returns its path as `import_zip`. |
| Advisory warnings on stderr during generation | `render` returns them as `warnings`. |
| `binding:` lines after a successful write | `render` returns them as `bindings`. |
| `settings:` findings; exit 1 when a stated setting did not land | `render` returns `settings`; exit 1 on a `fail` finding. |
| Brief warnings (slug divergence, structure advisories) | `init` returns `warnings`. |
| A bad model reply is re-sampled up to 3 times with the error fed back | `accept` rejects with the same error text and adds it to the job's prompt file; 3 rejections per job, and 3 rejected renders, end the run. |

## Intentionally dropped

| CLI | Why it has no equivalent |
|---|---|
| `--model` (`generate`, `preview`) | It selects the model the tool calls. The skill calls none; the content is written by the model running the skill. |
| `--verbose` | It streams model progress and prints per-model token usage. There is no stream and no usage to report. `jobs` shows progress. |
| Cost summary (`cost: N calls, ...`) | No API call is made, so there is nothing to price. |
| `ANTHROPIC_API_KEY` | Not read. |
| Schema-constrained output and extended thinking | Request features of the model API. The schema is instead printed in each prompt file and enforced at `accept`. |
| Concurrent fan-out with a bound of 6 | Replaced by one writer per ready job; how many run at once is up to the host. |

## Differences to know about

- **Goal assignments.** When the model's goal assignments are unusable, the CLI silently
  assigns every goal to the CEO. `accept` rejects the answer instead, so it can be written
  again. The fallback still applies to a single-agent company, where nothing is written.
- **Re-accepting upstream answers.** Replacing `identity` or `org` discards the answers
  written against the old one. The CLI has no equivalent because it never keeps partial work.
- **Bundle-facing model ids.** Each agent's `adapter.config.model` in the bundle is set by
  code from the brief, exactly as in the CLI. It is unrelated to the model that wrote the
  content.
