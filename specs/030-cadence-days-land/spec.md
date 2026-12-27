# Feature Specification: Stated cadence days land

**Feature Branch**: `030-cadence-days-land`

**Created**: 2026-10-02

**Status**: Draft

**Input**: User description: "A brief stating a cadence on days of the month ('goes out on the 8th and the 22nd') gets a routine on exactly those days. A cadence stated as every other week with no dates is scheduled on the 1st and 15th with a warning naming the substitution, instead of silently firing weekly or stopping the run. Stated dates always win. A warn-only post-generation check reports a stated day of the month that no routine fires on."

## Context

A brief's section 7 said a publication "goes out on the 8th and the 22nd", described as bi-weekly.
The generated routine fired every Monday, on the same morning and with the same assignee as another
routine. Two defects combine:

- **A cadence can state only one day of the month.** "The 8th and the 22nd" has nowhere to land, so
  the planner can only drop a date or the dates altogether.
- **"Every other week" silently becomes weekly.** A schedule trigger is a cron expression, and cron
  cannot express "every other week". The tool emits the weekly pattern for a bi-weekly cadence,
  which fires twice as often as stated, while the budget counts it as two wakes a month.

Separately, the existing advisory for a day of the month that does not occur in every month (the
29th–31st) is computed but never shown to the operator.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Stated days of the month land (Priority: P1)

An operator states a cadence on specific days of the month. The routine fires on exactly those days.

**Why this priority**: This is the reported failure: stated dates replaced by a different schedule.

**Independent Test**: A recurring task whose cadence states days 8 and 22 renders a routine whose
day-of-month field is `8,22`; the budget counts two wakes in an active month.

**Acceptance Scenarios**:

1. **Given** a monthly cadence on days 8 and 22, **When** the bundle renders, **Then** the routine's
   cron fires on days 8 and 22 of every month, and on no other day.
2. **Given** a bi-weekly cadence on days 8 and 22, **When** the bundle renders, **Then** it fires on
   days 8 and 22 — stated dates win — and nothing is reported as substituted.
3. **Given** a quarterly cadence on the 5th of stated months, **When** the bundle renders, **Then**
   the output is unchanged from today.

---

### User Story 2 - Every other week with no dates is substituted, visibly (Priority: P1)

An operator states "every other week" or "fortnightly" with no dates. The routine fires on the 1st
and 15th of each month, and the run prints a warning naming the task, the stated cadence and the
substitution. The run continues.

**Why this priority**: The substitution is the closest schedule cron can express (two evenly spaced
wakes a month, the same count the budget assumes). Silently firing weekly doubles the frequency;
stopping the run wastes the work already done for a value the operator can adjust after import.

**Independent Test**: A bi-weekly cadence with no days renders `1,15 * *` and the render emits one
warning naming the task slug and "1st and 15th".

**Acceptance Scenarios**:

1. **Given** a bi-weekly cadence with no stated days, **When** the bundle renders, **Then** the
   routine fires on days 1 and 15 and one warning names the task and the substitution.
2. **Given** a bi-weekly cadence stating a weekday but no dates ("every other Monday"), **When** the
   bundle renders, **Then** the routine fires on days 1 and 15 and the warning also says the stated
   weekday could not be kept.
3. **Given** a bi-weekly cadence stating dates, **When** the bundle renders, **Then** no substitution
   warning is emitted.

---

### User Story 3 - A stated day that no routine fires on is reported (Priority: P2)

After generation, the settings-coverage check reads section 7 for stated days of the month ("the
8th", "the 22nd") and reports, as a warning, each one that no routine in the written bundle fires on.

**Why this priority**: The planner carries stated detail into the cadence. This check is the
independent read of the output that shows whether it did. It is warn-only because it reads prose.

**Independent Test**: A written bundle whose only routine fires weekly, with a section 7 stating
"the 8th and the 22nd", yields two warn findings. A bundle firing on days 8 and 22 yields none.

**Acceptance Scenarios**:

1. **Given** section 7 states "on the 8th and the 22nd" and a routine fires on `8,22`, **Then** no
   finding.
2. **Given** the same section 7 and a routine firing weekly, **Then** one warn finding per stated day,
   and the run's exit status is unaffected.
3. **Given** section 7 states no ordinal day, **Then** no finding.

### Edge Cases

- A day above 28 in a list warns that it does not occur in every month (the existing advisory, now
  shown).
- Duplicate or unsorted days normalise to one sorted set; a single-day list is the same cadence as a
  single day, so existing bundles are unchanged.
- A day of the month outside 1–31 is rejected, as today.
- Ordinals not introduced by "the" ("3rd-party", "2nd editor") are not read as stated days.
- Two routines that now share days 1 and 15 are subject to the existing collision advisories.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A cadence MUST be able to state one or more days of the month for monthly, quarterly,
  yearly and bi-weekly frequencies.
- **FR-002**: The routine's day-of-month field MUST be exactly the stated days, sorted.
- **FR-003**: A bi-weekly cadence stating days of the month MUST fire on those days, with no
  substitution reported.
- **FR-004**: A bi-weekly cadence stating no days of the month MUST fire on days 1 and 15, and the
  render MUST emit one warning per such task naming the task, the stated cadence and the
  substitution; if the cadence stated weekdays, the warning MUST say they could not be kept.
- **FR-005**: No bi-weekly cadence may emit a weekly pattern.
- **FR-006**: Budget wake weighting MUST count the routine's actual firing days in an active month
  (stated days, or 2 for a substituted bi-weekly).
- **FR-007**: The existing advisory for a day of the month above 28 MUST reach the warn sink.
- **FR-008**: The planner's instructions MUST state the list form and that a bi-weekly cadence is
  recorded as bi-weekly (never rounded to weekly), with any stated dates.
- **FR-009**: The settings-coverage check MUST report, as `warn`, each day of the month stated in
  section 7 as "the <ordinal>" on which no routine in the written `.paperclip.yaml` fires; it MUST
  NOT affect the exit status.
- **FR-010**: Bundles whose cadences state at most one day of the month and are not bi-weekly MUST be
  byte-identical to today on every parity baseline.

### Key Entities

- **Cadence**: frequency plus optional weekdays, day(s) of the month and months.
- **Cadence substitution**: a task whose stated cadence cannot be expressed as stated, and the
  schedule used instead.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A cadence stating the 8th and the 22nd fires on those two days and no others, in 100%
  of tested frequencies that accept days of the month.
- **SC-002**: No bi-weekly cadence produces a weekly schedule.
- **SC-003**: Every substitution produces exactly one warning naming its task.
- **SC-004**: The post-generation check reports each unmatched stated day and nothing for matched
  ones; it can be shown to fail.
- **SC-005**: All existing parity baselines remain byte-identical; no paid run is needed to verify.

## Assumptions

- The 1st and 15th is the operator-chosen substitute for "every other week" with no dates
  (decided 2026-10-02).
- Clock times stay out of scope (held spec 019).
- Section 7 (`use_case_notes`) is where stated schedules live in a brief; section 11 canon is not
  scanned for days.
