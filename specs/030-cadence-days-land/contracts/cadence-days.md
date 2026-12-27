# Contract: cadence days and the bi-weekly substitution

## Cadence (`models/cadence.py`)

- `day_of_month: int | list[int] | None`. Values 1–31. A list normalises to sorted unique values;
  a one-element list normalises to the int, so a single stated day is one representation.
- `day_of_month` qualifies `monthly`, `quarterly`, `yearly` and `biweekly`. `months` still qualifies
  only `quarterly`/`yearly`; `days_of_week` only `weekly`/`biweekly`.
- `month_days` (property): the stated days as a tuple, or `()`.
- `warnings()`: one advisory per stated day above 28.

## Day pattern (`renderers/routines.py`)

| Cadence | Day pattern (dom month dow) |
|---|---|
| monthly, days D | `D * *` (D comma-joined) |
| quarterly/yearly, days D, months M | `D M *` |
| biweekly, days D | `D * *` |
| biweekly, no days | `1,15 * *` — **substitution** |
| weekly / daily | unchanged |

`cadence_advisories(tasks) -> list[str]`: for each recurring task, one message per substitution
(naming the task slug, "every other week", "the 1st and 15th", and any stated weekdays that could
not be kept) plus the cadence's own `warnings()`, prefixed with the task slug. Rendered through the
`warn` sink.

## Wakes per active month

`len(month_days)` when days are stated; 2 for a substituted bi-weekly; otherwise unchanged.

## Settings check, section 7 (`validators/settings_coverage.py`)

Stated days are `the <n>(st|nd|rd|th)` in `brief.use_case_notes`, case-insensitive, 1–31. A stated
day on which no `routines.*.triggers[*].cronExpression` day-of-month field fires (`*` fires on every
day) is a finding: section 7, reason `cadence-day`, severity `warn`.

## Postconditions (asserted by `tests/test_routines.py`, `tests/test_settings_coverage.py`)

- C1 `monthly [8, 22]` → `8,22 * *`; `[22, 8, 8]` normalises to `[8, 22]`; `[5]` dumps as `5`.
- C2 `biweekly [8, 22]` → `8,22 * *` and no advisory.
- C3 `biweekly` → `1,15 * *` and exactly one advisory naming the task; with `days_of_week` the
  advisory names the weekday.
- C4 no biweekly cadence yields a day pattern with a restricted day-of-week field.
- C5 wakes: `monthly [8,22]` → 2; `biweekly` → 2; `biweekly [1,10,20]` → 3.
- C6 `monthly [30]` → an advisory reaches the warn sink during render.
- C7 section 7 "the 8th and the 22nd" vs a weekly routine → two `warn` findings; vs `8,22` → none.
