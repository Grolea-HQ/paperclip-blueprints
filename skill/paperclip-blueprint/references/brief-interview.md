# Building the brief in conversation

Use this when the user has no brief file, or has only notes or a description. When there is
a project's worth of material to draw on, use [brief-from-context.md](brief-from-context.md)
instead. The result is
the same `brief.md` an uploaded brief would be: [brief-template.md](brief-template.md) filled
in. Nothing downstream changes.

## Contents

- [Rules](#rules)
- [Start from what the user already said](#start-from-what-the-user-already-said)
- [Rounds](#rounds)
- [Write, check, confirm](#write-check-confirm)

## Rules

- **Record, never invent.** The brief is the user's statement. A field the user has not
  answered is asked again or left empty where the template allows it; it is never filled
  with a plausible guess. Proposing wording is fine when it is offered as a proposal and the
  user accepts it.
- **Keep the user's words.** Tighten grammar; do not swap their terms for nicer ones. The
  generated company repeats these words to every agent.
- **Section 11 is verbatim.** Rubrics, tables, thresholds and procedures go in as given.
  Adding the template's markup (bold rule names, numbered italic part names) is formatting
  and is expected; rewording is not. Show the marked-up result and ask whether it still
  says what they meant.
- **Push back on thin answers once.** A one-line constraint or a vague goal produces a
  generic company. Ask one follow-up for the specific number, limit or example, then accept
  what the user gives.
- **Ask in rounds, not field by field.** A few related questions per message.

## Start from what the user already said

Read everything the user has provided (the request, pasted notes, attached documents) and
map it to template sections first. Tell the user what was taken from where, and ask only
about what is missing or unclear. Do not ask again for something already stated.

## Rounds

Sections 1–9 are required; 10–12 are optional and are skipped when the user has nothing.

| Round | Sections | Ask for | Check while asking |
|---|---|---|---|
| 1 | 1 Name and slug, 2 North star | What the company is called; the one outcome it exists to reach, with a number and a date | North star is an outcome, not an activity. "Publish weekly" is a task; "2,000 paid subscribers in 6 months" is an outcome |
| 2 | 3 Goals | Two to five measurable outcomes under the north star | Each is an outcome that still leaves work once reached; offer to restate a task-shaped goal and let the user choose |
| 3 | 4 We are, 5 We are not, 6 Constraints | What the company does; what it must never drift into; hard limits | At least two "we are not" entries and two constraints. Ask "what would a well-meaning agent do here that you would be unhappy about?" to draw them out |
| 4 | 7 Use case pattern | Read out the pattern list from the template; ask for a roster or headcount cap and which work recurs and how often | Notes here are binding on the org. Stated cadences become routines; unstated ones do not |
| 5 | 8 Governance, 9 Working pattern | `tight`, `balanced` or `loose`; review hours per week; monthly and one-time capital caps; timezone | The caps are numbers. Timezone is an IANA name such as `Europe/Helsinki` |
| 6 | 11 Operating canon | "Is there a rubric, checklist, threshold table or procedure the agents must follow exactly?" Ask the user to paste it | Verbatim rule above |
| 7 | 10 Adapters, 12 Run policy | Only if the user wants specific agents on another model or adapter, or bounded differently | One setting per line with an arrow for section 10; the template shows both formats |

The slug in section 1 is the user's choice; `init` reports it if it differs from the
platform's slug of the name.

## Write, check, confirm

1. Copy [brief-template.md](brief-template.md) and replace the placeholders. Keep every
   `## N.` heading and every bold field label exactly as the template has them: the parser
   reads those. Remove the template's guidance text and examples: some of it would be
   read as part of the answer. Do not leave `[bracketed placeholders]` in fields the user
   answered.
2. Run `bp.py validate --brief <brief.md>`. Turn each finding into a question for the user;
   do not repair the brief silently.
3. Show the user the finished brief (the answers, not the guidance text) and tell them where
   the file is, then end your turn. Start `init` only if they asked for a bundle and have
   confirmed the brief. They can edit the file and re-run
   at any time, and the same file works with the `blueprints` CLI.
