# Contract: settings-coverage check

`check_settings(bundle_dir, brief) -> list[SettingsFinding]` — run after the bundle is written.
Never raises on a finding; raises only if the bundle directory cannot be read.

## Reads

- `bundle_dir/.paperclip.yaml`: `agents.<slug>.role`, `.adapter.type`, `.adapter.config.model`,
  `.runPolicy.maxTurnsPerRun`, `.runPolicy.maxConcurrentRuns`, `.runPolicy.heartbeatEnabled`.
- `bundle_dir/agents/<slug>/AGENTS.md` frontmatter: `name`, `title`.
- `brief.adapter_preferences`, `brief.run_policy_preferences` (raw lines).

It does **not** read `CompanyConfig` or any value computed during rendering. Agent identity comes
from the files; expected values come from the line grammar and config constants.

## Finding

| Field | Meaning |
|---|---|
| `section` | `10` or `12` (a later kind, e.g. cadence, adds its own) |
| `line` | the brief line verbatim |
| `severity` | `fail` or `warn` |
| `reason` | `no-agent`, `ambiguous`, `mismatch`, `overridden`, `note` |
| `agent` | slug, when the finding concerns one agent |
| `expected` / `found` | for `mismatch`: the stated value and the value in `.paperclip.yaml` (`absent` if missing) |
| `detail` | for `no-agent`: available references; for `ambiguous`: candidates |

Severity: `no-agent`, `ambiguous`, `mismatch` → `fail`; `overridden`, `note` → `warn`.

## CLI

`generate`, after writing the bundle and printing the cost summary, prints each finding on stderr
as `settings: <severity>: <message>`. If any finding is `fail` it prints
`✗ N stated setting(s) did not land — bundle written to <dir> for inspection` and exits 1.
No findings ⇒ no output from the check, exit 0.

## Postconditions (asserted by `tests/test_settings_coverage.py`, `tests/test_cli.py`)

- C3.1 A bundle in which every stated setting landed yields no `fail` findings.
- C3.2 Corrupting one agent's `adapter.config.model` in the written `.paperclip.yaml` yields exactly
  one `mismatch` finding for that line and agent. Same for `adapter.type`, `maxTurnsPerRun`,
  `maxConcurrentRuns`, `heartbeatEnabled`, and for deleting the agent's `adapter`/`runPolicy` block.
- C3.3 A line naming no agent yields one `no-agent` finding listing the available references.
- C3.4 A note line yields one `warn` finding and does not change the exit status.
- C3.5 A brief with no section 10/12 lines yields no findings.
- C3.7 A Hermes setting with no stated id expects no model in `.paperclip.yaml`; a model appearing
  there is a `mismatch`.
- C3.6 `generate` exits 1 when a `fail` finding exists, with the bundle present on disk.
