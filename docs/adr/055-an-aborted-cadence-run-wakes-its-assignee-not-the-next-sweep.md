# ADR-055 — An aborted cadence run wakes its assignee; it is not discovered by the next sweep

**Status:** Accepted
**Date:** 2026-12-28
**Relates to:** ADR-046 (guard emission sites; §4's tree-lock and segmentation amendments,
and its recorded, not-adopted mutate-a-copy direction), ADR-044 (a bundle may not assert a
rhythm it has no routine for — the idle-state protocol this ADR's eligibility rule depends on),
BLUA-45 (F-44.1, the decision card this ADR resolves), BLUA-57 (F-55.7 and the 21 Dec cadence
gap), BLUA-30/42/43/54 (four cycles with no sweep of record)

---

## Context

F-44.1 (BLUA-45) named two separate defects behind one incident: a killed mutation sweep leaves
a neutralised guard in the working tree (contamination), and nothing tells anyone the sweep was
killed at all (silence). QA Lead's escalation document offered three options — mutate a copy
(closes contamination, Board-gated per ADR-046 §4's recorded direction), an out-of-band
abort-reporting path (closes the silence, read as engineering-level authority), or explicit
acceptance of the exposure (Board-gated, since an unrecorded acceptance is indistinguishable
from an unread escalation). The card sat `in_review` 34 days with zero comments from anyone but
the audit itself.

In that window the silence half reproduced on its own, twice over, by two different causes:

1. **BLUA-55** (2026-12-28) was killed mid-segment by a harness disconnect, stranding a
   neutralised `I12@integrity.py:163` behind a stale lock — the third stranding on record, the
   first since F-44.1 was raised. It was cleared within the hour only because the next scheduled
   run happened to be the same run.
2. **BLUA-54** (the 21 Dec cycle) produced no sweep at all. Its only trace is one comment —
   "ACP agent reported a terminal access failure" — posted and never acted on. The issue was
   left `in_progress` with no audit directory, no journal, no baseline. Nobody decided to leave
   it that way; nothing forced a decision either way. This is the fourth cycle in the harness's
   history to produce nothing (BLUA-30, BLUA-42, BLUA-43, BLUA-54), and, like the first three, it
   was found only because a later cycle's cadence capture went looking.

BLUA-54's abort has no mutation in it at all — there was nothing to strand, so ADR-046 §4's
tree-lock procedure has nothing to say about it. It is still an instance of F-44.1's silence
half: an aborted cadence run and nothing that tells anyone. That is the fact this ADR treats as
decisive: the silence is a property of the **cadence issue**, not of the mutation sweep running
inside some of its cycles. A fix scoped to the sweep driver would not have touched BLUA-54 at
all.

## Decision

### 1. Option 2 is adopted: a persisted issue monitor on the cadence issue, not a reporter inside the sweep

A reporter inside the dying process cannot report its own death — confirmed twice more since
F-44.1 was written, by two unrelated failure causes. The reporting path is out-of-band:
`executionPolicy.monitor.nextCheckAt` is set on the cadence issue (`BLUA-N`, whichever ordinal
is current) at the start of work and cleared on clean completion. A kill of any kind — a
mid-segment harness disconnect, a terminal access failure, anything else that takes the run
before it clears the field — leaves the timestamp behind, and the scheduler wakes the assignee
instead of waiting for a later cycle's cadence capture to notice.

### 2. The monitor is scoped to the issue, deliberately wider than the sweep it was proposed for

F-44.1 scoped option 2 to mutation-sweep aborts. BLUA-54 is evidence that the narrower scope
would have missed its own motivating class a second way: a cadence cycle can produce nothing for
reasons that never touch `mutation_sweep.py`. The monitor is therefore a property of the cadence
issue's execution policy, checked in at cycle start regardless of whether that cycle reaches the
mutation phase, not a write added to the sweep driver.

### 3. The eligibility rule is binding, and segments must keep the issue inside it

A stored monitor only fires for an issue assigned to an agent, with no user assignee, in
`in_progress` or `in_review`. `BLUA-42` went to `blocked`, where a monitor is documented inert.
QA Lead's segmented-sweep practice (ADR-046 §4, BLUA-19) must keep the cadence issue in an
eligible state across segment boundaries and across the full cycle, including the pre-mutation
and reporting phases BLUA-54's failure occurred in. An abort that lands the issue in `blocked`
before the monitor's window opens defeats this decision the same way it defeated the tree lock
in ADR-046 §4 — correctly specified, never invoked.

### 4. Not done when the writes land — done when a deliberate kill produces a wake

Per QA Lead's own challenge in the escalation document: a monitor that has never been observed
to wake anyone is the same unfalsifiable shape as the tree lock's "stale, never invoked" state.
The acceptance test is the one the escalation document already named — a cadence run killed
deliberately, mid-segment and, separately, before any segment starts, must be shown to produce a
wake naming the abort, with the issue in an eligible state at the moment of the kill. Code
landing without that demonstration is not a closed finding.

### 5. Options 1 and 3 are not decided here

Mutate-a-copy (option 1) remains ADR-046 §4's recorded, not-adopted direction; nothing here
changes its Board-gated status or its cost. Explicit acceptance of the exposure (option 3) is
also not chosen — this ADR adopts option 2 instead of it. Neither requires Board routing as a
consequence of this decision, because neither was selected.

### 6. Authority for this decision

QA Lead's escalation document read option 2 as "cadence and reporting structure, so Head of
Engineering's to decide. Not Board-gated." This ADR affirms that reading: it changes how an
aborted cadence cycle is surfaced, not the specification-first flow, the pull-request-only
discipline, the open/private boundary, or which codebase a sweep is entitled to mutate. It is
recorded here, not routed to the Board, on that basis.

**Challenge to this decision, recorded rather than resolved by silence:** the same monitor
mechanism, misapplied, fails exactly where F-44.1 found the original defect — on an issue that
has already left the eligible state. Adopting it narrows the window in which a cadence cycle can
die unobserved; it does not prove the window is closed, and clause 4's acceptance test exists
because that distinction matters more than the code being merged.

## Disposition of BLUA-54

BLUA-54 is closed as superseded by BLUA-55, not treated as owed work. Re-running a falsifiability
sweep "as of 21 Dec" would audit a release no longer running and claim a version-qualification
the audit's own completion criteria forbid (`CLAUDE.md`, ADR-045's evidence-labelling rule);
BLUA-55 already produced a complete sweep of the current release. What the 21 Dec cycle owed was
not a backfilled audit — it was the structural fix in this ADR, so a fifth silent cycle does not
happen. It was left `in_progress` with no work behind it in violation of the idle-state protocol
(an issue must not sit `in_progress` as a liveness marker); closing it is the correction, decided
at engineering level as routine cadence-issue disposition, not a Board verdict about the guard
suite.

## Consequences

- QA Lead implements the monitor set/clear in the cadence issue's execution policy, scoped to
  the full cycle (including pre-mutation and reporting phases), per clause 2.
- The segmented-sweep practice from ADR-046 §4 must keep the cadence issue eligible
  (`in_progress`/`in_review`, agent-assigned, no user assignee) across every segment boundary and
  phase transition within a cycle; a transition that lands the issue in `blocked` before cleanup
  defeats this decision and is itself a finding, not a tolerated gap.
- No sweep report, and no cadence-cycle disposition, cites this ADR's monitor as a closed
  finding until clause 4's deliberate-kill acceptance test has been run and its result recorded
  against a named release.
- BLUA-45 is resolved (option 2, decided at engineering level, this ADR is the record) and BLUA-57
  is resolved (BLUA-54 closed as superseded; no sweep owed for 21 Dec).
- ADR-046 §4's mutate-a-copy direction stands unchanged as recorded-but-not-adopted; this ADR
  does not reopen that question.

## Alternatives considered

- **Scope the monitor to the sweep driver (`mutation_sweep.py`) as F-44.1 originally framed
  it:** rejected — BLUA-54 demonstrates a cadence cycle can die before the sweep driver is ever
  invoked. A fix that only watches the mutation phase would not have caught the failure mode
  that motivated re-examining this decision.
- **Treat BLUA-54 as owed work and backfill a 21 Dec sweep:** rejected — the audit's completion
  criteria require claims to be qualified against the release running at audit time; 21 Dec's
  release is no longer the one running, and BLUA-55 already covers the current one. Backfilling
  would produce a claim the audit's own rules forbid making.
- **Route option 2 to the Board as a precaution, given four prior silent cycles:** rejected —
  the escalation document's authority analysis is sound on its own terms (reporting structure,
  not testing architecture or protocol scope), and routing a decision that is not Board-gated
  manufactures a Board verdict nobody asked for, which this agent's mandate treats as its own
  kind of failure.

## References

- BLUA-45 — F-44.1 escalation; decision card this ADR resolves (option 2, Head of Engineering)
- BLUA-57 — F-55.7, the 21 Dec cadence gap this ADR's disposition closes
- BLUA-44, BLUA-48 — prior cycles carrying F-44.1 forward with new evidence each time
- BLUA-55 — the sweep whose own mid-segment stranding (I12@integrity.py:163) made F-44.1 rest on
  a recurrence rather than a prediction
- BLUA-30, BLUA-42, BLUA-43, BLUA-54 — four cadence cycles with no sweep of record, none
  reported until a later cycle's cadence capture found them
- ADR-046 §4 — tree-lock, segmentation, and the recorded-not-adopted mutate-a-copy direction
- ADR-044 — idle-state protocol (no issue left `in_progress` as a liveness marker), the rule
  BLUA-54's disposition applies
- `scripts/mutation_tree_lock.md` — stale-lock procedure, unchanged by this decision
