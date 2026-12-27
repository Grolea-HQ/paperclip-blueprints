# Platform compatibility

What generated bundles have been verified to do against a running Paperclip, when, and how far that
verification reaches. This is the single home for the dated claim — nothing else in this repository
restates it, because two copies of an expiring fact eventually disagree and the one that gets
updated is never the one being read.

The posture behind this file — how a revision is detected, what is claimed, what expires — is
[ADR-042](adr/042-platform-revision-posture-and-bundle-facing-honesty.md).

---

## Verified

**2026-12-27, against Paperclip v2026.1214.0.**

Two generated bundles were imported as new companies, with agents and routines paused, and each
imported company was compared with its bundle field by field: one of 5 agents, 3 projects, 5 tasks
and 2 routines, and one of 2 agents. Compared: company description; each agent's name, title,
reporting line, model, budget, instruction files and skill list; each project's name, description
and lead; each task's title, assignee and status; each routine's assignee, schedule and timezone.
**Nothing differed**, and nothing ran.

The importer gave two kinds of warning:

- Bundles declare no schema revision, so the importer reads them as revision 5 and reports that
  they predate nine task-data capabilities (label, blocker, document, work product, monitor,
  attachment, embedded image, task timestamp, parent link transfer). Nothing is lost: generated
  bundles carry none of that data. This tool emits no schema-revision key; see ADR-042.
- One warning per built-in skill an agent lists, saying the skill is not in the package. Those
  skills are in the instance's own catalog and were attached.

**Run limits.** The importer does not read the per-agent `runPolicy` block. Each agent's
concurrent-run limit is also written under `runtime.heartbeat`, which it does read (ADR-054); an
import on 2026-12-27 showed the stated limits arriving. The turn cap is not applied by import.

### Bundles generated before ADR-053

They import without error but arrive with quote marks around multi-word names, with no skills
attached to agents, and with no project leads. The 2026-08-18 check recorded here earlier did not
compare the imported company with the bundle, so it did not show this. Regenerate such a bundle
before importing it.

## How far this reaches

**It expires.** The claim is against one platform revision on one date. A later revision may change
what imports, and this file does not update itself. If the platform has moved since the date above,
the claim above is history, not a guarantee.

**Live import is the only oracle.** This project validates bundles against the schemas it targets,
but a schema check cannot detect that the platform's own data model has moved underneath it. Every
revision this project has noticed was noticed by importing.

**The version qualification is coarse.** This is a pre-release project: the version is written by
hand in the package metadata, there are no release tags, and it moves only when someone remembers to
move it. So the stamp in a bundle's `README.md` identifies a range of builds, not a build.

The claim covers bundles generated **after ADR-053**. The version stamp did not move with that
change, so it cannot tell such a bundle from an earlier one. The files can: a covered bundle's
`AGENTS.md` lists its skills as quoted items, `skills: ["a", "b"]`.

If you need to know precisely what a bundle was generated against, regenerate it. For a pre-release
tool that costs a few dollars of model spend, which is a better answer than a stamp implying a
precision it does not have.

## What would change this file

- A platform revision that changes what imports, observed by importing.
- A generated bundle that begins to carry one of the capabilities named above, which would make the
  declared-revision question load-bearing rather than cosmetic (ADR-042).
- A release process with tags, after which this file can be keyed per release rather than per range.
