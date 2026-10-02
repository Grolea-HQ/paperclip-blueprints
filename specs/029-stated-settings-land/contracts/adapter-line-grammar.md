# Contract: section 10 line grammar

A section 10 list item is either a **setting** or a **note**.

- **Setting**: contains an arrow — `→`, `->` or `=>`. Left of the first arrow: agent references
  (see `agent-references.md`). Right: the setting.
- **Note**: no arrow. Never parsed for a setting, whatever words it contains. Reported as a note the
  tool does not carry (severity `warn`).

## Setting vocabulary (right-hand side, case-insensitive, whole words after slugifying)

A provider/model id (`something/something`) is lifted out of the setting before its words are
read, so an id's own words never count as vocabulary.

| Kind | Words | Carries |
|---|---|---|
| Top tier | `top-tier` / `top tier`, `stronger`, `strongest`, `opus` | `claude_local`, model = the bundle-facing top-tier model |
| Balanced tier | `balanced`, `sonnet` | `claude_local`, model = the bundle-facing balanced model |
| Claude adapter | `claude`, `claudelocal` (`claude_local`) | `adapter.type: claude_local` (the default) |
| Codex adapter | `codex`, `codexlocal` (`codex_local`) | `codex_local`, model = the codex model |
| Hermes adapter | `hermes`, `hermeslocal` (`hermes_local`) | `hermes_local`; model = the stated id, or none emitted |
| OpenCode adapter | `opencode`, `opencodelocal` (`opencode_local`) + a provider/model id | `opencode_local`, model = the stated id |
| Not carried | `manifest` | rejected |

Other words (`on`, `the`, `model`, `use`, …) are ignored.

## Rejected at brief validation (before any generation call)

- R-A a setting naming Manifest routing;
- R-B a setting with no tier and no carried adapter;
- R-C a setting naming both tiers, two adapters, or two provider/model ids;
- R-D a Claude tier with a non-Claude adapter;
- R-E a setting with nothing left of the arrow;
- R-F a provider/model id with an adapter that does not take one (Claude, codex);
- R-G OpenCode without a provider/model id (the importer rejects it).

Each rejection names the line and the carried vocabulary.

## Resolution

- A setting naming only a tier keeps the agent's adapter type (`claude_local`) and sets the model.
- A setting naming only the Claude adapter keeps the agent's default model.
- Several lines naming one agent: later line wins; the earlier line is reported as overridden
  (`warn`) for that agent.

## Postconditions (asserted by `tests/test_adapter.py`)

- C2.1 `writer, editor → stronger model` sets both to the top-tier model.
- C2.2 `illustrator → codexlocal` sets `codex_local` with the codex model.
- C2.3 `Writing and editing → claudelocal on the stronger model` matches no agent in an org of
  `writer`/`editor` and is reported, not dropped.
- C2.4 `designer → manifest`, `designer → opencodelocal` and `x → gpt` are rejected by brief
  validation.
- C2.7 `illustrator → hermeslocal` sets `hermes_local` with no model; with
  `openrouter/<model>` it sets that model. `illustrator → opencodelocal provider/model` sets
  `opencode_local` with that model.
- C2.5 `I have a coding plan, route opencode workers there` is a note: not rejected, reported.
- C2.6 `CEO → claudelocal opus` on an org whose root has `role: ceo` renders a `.paperclip.yaml`
  identical to the same org with no section 10 line.
