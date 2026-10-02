"""OrgPlan — the org_planner skeleton that fixes every slug and cross-reference
before content fan-out (v0.1b, R-001).

OrgPlan is a transient planning object, not a bundle artifact, but it carries the
structural invariants (single root, acyclic reporting, span-of-control ≤7,
resolvable owner/project/assignee, unique slugs) that gate the fan-out — so they
are enforced here, at the model level, before any expensive content call
(contracts/org-plan.md).
"""

from __future__ import annotations

import re

from pydantic import BaseModel, field_validator, model_validator

from ..patterns.builtins import BUILTIN_SKILLS
from .cadence import Cadence

_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

# P-PAT-3: no manager (CEO included) owns more than this many direct reports.
SPAN_OF_CONTROL = 7


def _check_slug(v: str) -> str:
    if not _SLUG_RE.match(v):
        raise ValueError(f"slug must be lowercase-hyphenated: {v!r}")
    return v


def planned_role(reports_to: str | None) -> str | None:
    """The Paperclip role an agent imports with: ``ceo`` for the org root, else none.

    One definition, read where agents are generated and where planner bindings are checked, so
    "CEO" names the same agent before and after content generation (feature 031).
    """
    return "ceo" if reports_to is None else None


class AgentStub(BaseModel):
    """One planned agent: enough to drive per-agent content generation."""

    slug: str
    name: str
    title: str
    reports_to: str | None
    skills: list[str]

    @property
    def role(self) -> str | None:
        """The role this agent will import with (see :func:`planned_role`)."""
        return planned_role(self.reports_to)

    @field_validator("slug")
    @classmethod
    def _slug_shape(cls, v: str) -> str:
        return _check_slug(v)

    @field_validator("skills")
    @classmethod
    def _at_least_one_skill(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("an agent must reference at least one skill")
        return v


class ProjectStub(BaseModel):
    """One planned starter project."""

    slug: str
    name: str
    owner: str

    @field_validator("slug")
    @classmethod
    def _slug_shape(cls, v: str) -> str:
        return _check_slug(v)


class TaskStub(BaseModel):
    """One planned starter task, linked to a project and an assignee."""

    slug: str
    name: str
    project: str
    assignee: str
    recurrence: Cadence | None = None
    """Structured cadence for genuinely schedule-driven standing work, else None (ADR-022 US3;
    feature 018). org_planner sets it — a whole-org structural decision — and states every day
    the brief states, because a day discarded here has no later channel. A legacy cadence string
    is coerced on input."""
    depends_on: list[str] = []
    """Slugs of tasks whose output this task consumes (feature 018). Recorded by org_planner,
    which knows the relationship because it created the tasks."""

    @field_validator("recurrence", mode="before")
    @classmethod
    def _coerce_recurrence(cls, v: object) -> object:
        return Cadence.coerce(v) if isinstance(v, str) else v

    @field_validator("slug")
    @classmethod
    def _slug_shape(cls, v: str) -> str:
        return _check_slug(v)


class SettingBinding(BaseModel):
    """The planner's record of which agents a stated brief setting means (feature 031, ADR-049).

    A section 10 or 12 line names agents in the operator's words, written before any slug
    exists. The planner, which invents the roles, records which of its agents each line means.
    ``line_id`` is the id the prompt gave the line (``"10.1"``, ``"12.2"``); an empty ``agents``
    list must say why in ``reason``.
    """

    line_id: str
    agents: list[str]
    reason: str = ""


class OrgPlan(BaseModel):
    """The planned org skeleton: agents + projects + tasks, fully cross-referenced."""

    agents: list[AgentStub]
    projects: list[ProjectStub] = []
    tasks: list[TaskStub] = []
    setting_bindings: list[SettingBinding] = []

    @model_validator(mode="after")
    def _check_structure(self) -> OrgPlan:
        if not self.agents:
            raise ValueError("org plan must contain at least one agent")

        agent_slugs = [a.slug for a in self.agents]
        _require_unique(agent_slugs, "agent")
        _require_unique([p.slug for p in self.projects], "project")
        _require_unique([t.slug for t in self.tasks], "task")
        agent_set = set(agent_slugs)
        project_set = {p.slug for p in self.projects}

        # Single root.
        roots = [a.slug for a in self.agents if a.reports_to is None]
        if len(roots) != 1:
            raise ValueError(
                f"org plan must have exactly one root (reports_to=null); found {roots}"
            )

        # Managers resolve.
        for a in self.agents:
            if a.reports_to is not None and a.reports_to not in agent_set:
                raise ValueError(f"agent {a.slug!r} reports to unknown manager {a.reports_to!r}")

        _check_acyclic(self.agents)

        # Span-of-control (P-PAT-3).
        direct_reports: dict[str, int] = {}
        for a in self.agents:
            if a.reports_to is not None:
                direct_reports[a.reports_to] = direct_reports.get(a.reports_to, 0) + 1
        over = {m: n for m, n in direct_reports.items() if n > SPAN_OF_CONTROL}
        if over:
            raise ValueError(
                f"span-of-control exceeded (limit {SPAN_OF_CONTROL}): "
                + ", ".join(f"{m} has {n} reports" for m, n in sorted(over.items()))
            )

        # Ownership / assignment resolve.
        for p in self.projects:
            if p.owner not in agent_set:
                raise ValueError(f"project {p.slug!r} owned by unknown agent {p.owner!r}")
        task_set = {t.slug for t in self.tasks}
        for t in self.tasks:
            # Declared dependencies must resolve, exactly as project/assignee must. A dangling
            # dependency would otherwise reach render as an unreportable silence.
            for dep in t.depends_on:
                if dep == t.slug:
                    raise ValueError(f"task {t.slug!r} declares a dependency on itself")
                if dep not in task_set:
                    raise ValueError(f"task {t.slug!r} depends on unknown task {dep!r}")
            if t.project not in project_set:
                raise ValueError(f"task {t.slug!r} references unknown project {t.project!r}")
            if t.assignee not in agent_set:
                raise ValueError(f"task {t.slug!r} assigned to unknown agent {t.assignee!r}")

        return self

    @property
    def skill_slugs(self) -> list[str]:
        """The custom skills that need a ``SKILL.md``: the de-duplicated union of every
        agent's skills in first-seen order, EXCLUDING built-in slugs (ADR-023).

        Built-in skills are instance-provided and resolved by slug against the catalog,
        so they never get a generated ``skills/<slug>/SKILL.md``. Excluding them here is
        the single point that keeps them out of the skill-generation fan-out.
        """
        seen: list[str] = []
        for a in self.agents:
            for s in a.skills:
                if s not in seen and s not in BUILTIN_SKILLS:
                    seen.append(s)
        return seen


def _require_unique(slugs: list[str], kind: str) -> None:
    dupes = {s for s in slugs if slugs.count(s) > 1}
    if dupes:
        raise ValueError(f"duplicate {kind} slug(s): {sorted(dupes)}")


def _check_acyclic(agents: list[AgentStub]) -> None:
    parent = {a.slug: a.reports_to for a in agents}
    for start in parent:
        seen = {start}
        cur = parent[start]
        while cur is not None:
            if cur in seen:
                raise ValueError(f"reporting graph has a cycle through {cur!r}")
            seen.add(cur)
            cur = parent.get(cur)
