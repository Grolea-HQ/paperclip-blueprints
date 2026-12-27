# Contract: agent references (sections 10 and 12)

One resolver answers "which agents does this stated reference name" for both adapter preferences
(section 10) and run-policy overrides (section 12). Pure; no I/O.

## Inputs

- `text`: the reference text of one line (section 10: left of the arrow; section 12: left of the
  first colon).
- `agents`: each with `slug`, `title`, `name`, and optional `role`.

An agent's **references** are `slug`, `slugify(title)`, `slugify(name)`, and `role` when set.
"Contains X" means X appears as a whole hyphen-delimited run after slugifying.

## Resolution of one reference `r`

| # | Rule | Result |
|---|---|---|
| R1 | `r` is `all <noun>` or `every <noun>` | every agent with a reference containing `singular(noun)` (one trailing `s` removed if present). Empty ⇒ no match. |
| R2 | some agent reference is contained in `r` | those agents; an agent whose matched reference is nested inside another matched agent's reference is dropped (most specific wins). |
| R3 | otherwise, exactly one agent has a reference containing `r` | that agent. |
| R4 | otherwise, two or more agents have a reference containing `r` | **ambiguous** — nothing matched; candidates reported. |
| R5 | otherwise | **no match** — available references reported. |

No stemming, synonyms or inflection beyond R1's single `s`.

## Splitting (section 10 only)

The left side is split on commas and on the word `and`, and each part resolves independently; the
line's outcome is the union of matches plus every part's ambiguity / no-match. It is not split when
the whole text is exactly one agent's reference (a title containing "and"). (Amended by feature 031:
a partial whole-text match used to stop the split, silently dropping the other parts.)

## Postconditions (asserted by `tests/test_agent_refs.py`)

- C1.1 A root agent with `role: ceo` is named by `CEO` whatever its slug and title.
- C1.2 `writer` names `staff-writer` when it is the only agent containing `writer`.
- C1.3 `editor` with agents `copy-editor` and `managing-editor` is ambiguous and matches nothing.
- C1.4 `writing` never names `writer`; `Writing and editing` names nothing in an org of `writer` and
  `editor` (each part fails R2–R4).
- C1.5 `All engineers` names every agent whose reference contains `engineer`.
- C1.6 `senior-analyst` with agents `analyst` and `senior-analyst` names only `senior-analyst`.
- C1.7 An agent with no role is never matched by a role word.
