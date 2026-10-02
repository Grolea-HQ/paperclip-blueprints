# Contract: planner setting bindings

## Ids (`renderers/bindings.py::stated_setting_lines`)

`10.n` for each section 10 list item n (1-based) that is a setting (has an arrow); `12.n` for each
section 12 item. Notes get no id. A brief with none yields `[]`, and the planner prompt then has no
binding section and the call no binding check.

## Reply (`models/org_plan.py`)

`OrgPlan.setting_bindings: list[SettingBinding]`; `SettingBinding = {line_id, agents: [slug], reason}`.
`AgentStub.role` is `planned_role(reports_to)` — `ceo` for the root — the same rule agent generation
uses, so "CEO" names the same agent at plan time and after.

## Soundness (`binding_problems`), checked on every planner reply via the `complete_json` check

| Problem | Result |
|---|---|
| id not offered | re-sample |
| id bound twice | re-sample |
| slug not in this plan | re-sample |
| empty agents, empty reason | re-sample |
| omits an agent the line names exactly (resolver `exact`: R1 group or R2) | re-sample |
| id not bound at all | not a problem: the line resolves by name |

Three failed attempts fail the plan (the existing `complete_json` budget). A plan that fails its own
structural validation is judged after the call, as before.

## Use (`resolve_stated_line`)

Render (`adapter`, `run_policy`) and the settings check resolve a line through one helper: bound and
non-empty → those agents (agent order); bound and empty → `no-agent` issue carrying the reason;
unbound → name resolution (feature 029). `CompanyConfig.setting_bindings` carries the plan's
bindings; `build_and_write(on_config=...)` hands the config to the CLI.

## Printed (`describe_bindings`)

One line per stated setting, on stderr, prefixed `binding: `:
`<id> '<line>' → <slugs | nothing: <reason>> (bound by planner | by name)`.

## Postconditions (asserted by `tests/test_bindings.py`, `tests/test_agent_refs.py`, `tests/test_cli.py`)

- C1 ids as above; notes excluded; no settings ⇒ no lines.
- C2 each problem in the table is named; a sound binding, an empty binding with a reason and an
  unbound line have no problems.
- C3 an unsound reply is re-sampled with the reason in the next prompt; persistent unsoundness fails
  the plan; bindings survive project-slug normalisation.
- C4 every stated line is printed with its source.
- C5 bound lines land on the bound agents in `.paperclip.yaml`; the check verifies them and catches a
  corrupted value; an empty binding fails with the planner's reason.
- C6 (amends 029) a reference list is split unless the whole text is exactly one agent's reference:
  `CEO, writer` reaches both.
