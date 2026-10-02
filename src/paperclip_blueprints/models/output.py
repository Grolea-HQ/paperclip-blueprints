"""CompanyConfig — the composite the renderer consumes.

Mode-aware (R-007): ``single`` holds the v0.1a 9-file subset (one agent, one
skill, no projects/tasks/operations); ``full`` holds the complete multi-agent
bundle. The mode discriminator lets the type itself enforce each mode's
cardinality invariants. Graph-level checks (acyclic, span-of-control) live on
``OrgPlan`` and the bundle validator (US3); here we enforce only mode cardinality,
the single-root rule, and skill cross-reference closure.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..patterns.builtins import BUILTIN_SKILLS
from .agent import AgentDefinition
from .company import CompanyDefinition
from .goal import GoalHierarchy
from .input import CompanyBrief
from .operations import OperationsDefinition
from .org_plan import SettingBinding
from .project import ProjectDefinition
from .skill import SkillDefinition
from .task import TaskDefinition


class CompanyConfig(BaseModel):
    """All generated artifacts for a bundle, single-agent or full multi-agent."""

    mode: Literal["single", "full"] = "full"
    brief: CompanyBrief
    company: CompanyDefinition
    agents: list[AgentDefinition]
    skills: list[SkillDefinition]
    projects: list[ProjectDefinition] = Field(default_factory=list)
    tasks: list[TaskDefinition] = Field(default_factory=list)
    operations: OperationsDefinition | None = None
    setting_bindings: list[SettingBinding] = Field(default_factory=list)
    """The planner's binding of each stated section 10/12 line to agents (feature 031). Empty for
    a bundle whose brief states none, or whose planner bound none — those lines resolve by name."""
    goal_hierarchy: GoalHierarchy | None = None
    """The reasoned north-star → sub-goals tree (ADR-025). Additive and optional: a bundle
    may carry only the flat ``company.goals`` list (backward-compat), but when present every
    goal's ``owner`` must resolve to a real agent in the org."""

    @model_validator(mode="after")
    def _check_mode(self) -> CompanyConfig:
        roots = [a for a in self.agents if a.reports_to is None]
        if self.mode == "single":
            if len(self.agents) != 1:
                raise ValueError("single-agent bundle must have exactly one agent")
            if len(self.skills) != 1:
                raise ValueError("single-agent bundle must have exactly one skill")
            if self.projects or self.tasks:
                raise ValueError("single-agent bundle must have no projects or tasks")
            if self.operations is not None:
                raise ValueError("single-agent bundle must not have operations")
        else:  # full
            if len(roots) != 1:
                raise ValueError(
                    f"full bundle must have exactly one root agent (reports_to=null); "
                    f"found {[a.slug for a in roots]}"
                )
            if not self.projects:
                raise ValueError("full bundle must have at least one project")
            if not self.tasks:
                raise ValueError("full bundle must have at least one task")
            if self.operations is None:
                raise ValueError("full bundle must have operations")
            # Built-in skills (ADR-023) resolve against the instance catalog, not the
            # bundle, so they are valid references even without a generated SKILL.md.
            skill_slugs = {s.slug for s in self.skills}
            for a in self.agents:
                missing = set(a.skills) - skill_slugs - BUILTIN_SKILLS
                if missing:
                    raise ValueError(
                        f"agent {a.slug!r} references skill(s) with no SKILL.md: {sorted(missing)}"
                    )
        # Goal-hierarchy owner closure (ADR-025): the tree's structural invariants are
        # enforced on GoalHierarchy; here — where the org is known — every goal owner must
        # resolve to a real agent. Applies in either mode when a hierarchy is present.
        if self.goal_hierarchy is not None:
            agent_slugs = {a.slug for a in self.agents}
            for goal in self.goal_hierarchy.goals:
                if goal.owner not in agent_slugs:
                    raise ValueError(
                        f"goal {goal.slug!r} owner {goal.owner!r} is not an agent in the org"
                    )
        return self
