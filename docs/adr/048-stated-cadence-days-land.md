# ADR-048: Stated cadence days land; every other week becomes the 1st and 15th, visibly

## Status

Accepted

## Date

2026-10-02

## Context

A brief stated a cadence "on the 8th and the 22nd", described as bi-weekly. The routine fired every
Monday. A cadence could hold only one day of the month, so two stated dates had nowhere to land.
A `biweekly` cadence emitted the weekly pattern, because a schedule trigger is a cron expression
and cron cannot count weeks. So the routine fired twice as often as stated, while the budget
counted two wakes a month. Separately, the advisory for a day above the 28th was computed but
never shown.

## Decision

- `Cadence.day_of_month` holds one or more days. A one-day list normalises to the plain int, so
  one stated day has one representation and existing bundles are byte-identical.
- Bi-weekly takes stated days of the month and fires on them. **Stated dates always win.**
- Bi-weekly with no dates fires on **the 1st and 15th**. The render warns, naming the task, the
  substitution, and any stated weekday that could not be kept. The run continues. No bi-weekly
  cadence emits a weekly pattern.
- Budget wakes count the days the routine actually fires on in an active month.
- Cadence advisories (substitutions, days above the 28th) go to the render `warn` sink.
- The planner's instructions show the list form and record "every other week" as bi-weekly,
  never rounded to weekly.
- The settings-coverage check (ADR-047) reports, as **warn only**, each day stated in section 7 as
  "the <ordinal>" on which no routine fires every month. It reads prose, so it never gates.

## Consequences

- "The 8th and the 22nd" schedules on those days whether the brief calls it monthly or bi-weekly.
- An every-other-week cadence fires twice a month on fixed dates rather than every fourteen days.
  The operator is told, and can state dates or edit the cron.
- Two substituted routines share days 1 and 15. The existing collision advisories cover that.
- The ordinal scan misses dates not phrased "the 8th" (for example "8 and 22"); those are not
  checked.

## Alternatives considered

- **Stop the run on an unschedulable bi-weekly:** rejected by the operator. It wastes the work
  already done for a value the operator can adjust after import.
- **Keep emitting the weekly pattern:** rejected. It is twice the stated frequency, silently.
- **First and third weekday:** rejected. Standard five-field cron cannot express an nth weekday.
- **Reject bi-weekly in the cadence schema:** rejected. Under constrained output the planner would
  round to weekly, which is the original failure.

## References

- `specs/030-cadence-days-land/spec.md`, `contracts/cadence-days.md`
- ADR-036 (routine scheduling defaults), ADR-038 (stated schedules), ADR-047 (settings coverage)
