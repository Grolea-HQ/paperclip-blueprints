"""Planner-recorded setting bindings: ids, soundness, and what the operator is shown.

Feature 031 / ADR-049. A brief that leaves the org open cannot reliably name agents in sections 10
and 12, because the planner invents the names. So the planner records, per stated setting line,
which of its agents the line means. This module is the deterministic side of that judgement:

* :func:`stated_setting_lines` gives each setting line a stable id (``10.n`` / ``12.n``, n its
  position among the section's list items), which is what the prompt offers and the planner
  returns. Section 10 notes (no arrow) are not settings and get no id.
* :func:`binding_problems` is the guardrail run on every planner reply: ids and slugs must
  exist, an id is bound once, an empty binding says why, and an agent the line names *exactly*
  (by slug, title, name, role or explicit group) must be included — so ``CEO → balanced`` can
  never be re-pointed by judgement. A problem re-samples the planner (the ADR-043 seam).
* :func:`bound_agents` / :func:`describe_bindings` turn the result into what renders and what is
  printed. A line the planner left unbound falls back to name resolution (feature 029) and is
  printed as such, so every line's source is visible.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..models.input import CompanyBrief
from ..models.org_plan import SettingBinding
from .adapter import parse_adapter_line
from .agent_refs import AgentRef, resolution_issues, resolve_reference
from .run_policy import parse_run_policy_line


@dataclass(frozen=True)
class StatedLine:
    """One setting line from the brief, with the id the planner binds it by."""

    id: str
    section: int
    line: str
    refs: str


def stated_setting_lines(brief: CompanyBrief) -> list[StatedLine]:
    """Every section 10 setting (arrow) line and every section 12 line, with stable ids."""
    out: list[StatedLine] = []
    for i, line in enumerate(brief.adapter_preferences or [], start=1):
        parsed = parse_adapter_line(line)
        if parsed is not None:
            out.append(StatedLine(f"10.{i}", 10, line, parsed.refs))
    for i, line in enumerate(brief.run_policy_preferences or [], start=1):
        out.append(StatedLine(f"12.{i}", 12, line, parse_run_policy_line(line)[0]))
    return out


def binding_problems(
    agents: Sequence[AgentRef],
    lines: Sequence[StatedLine],
    bindings: Sequence[SettingBinding],
) -> list[str]:
    """Everything unsound about a planner's bindings; empty when they can be used.

    An unbound line is not a problem: it falls back to name resolution.
    """
    by_id = {sl.id: sl for sl in lines}
    slugs = {a.slug for a in agents}
    problems: list[str] = []
    seen: set[str] = set()
    for b in bindings:
        if b.line_id not in by_id:
            problems.append(
                f"setting_bindings names line {b.line_id!r}, which is not one of "
                f"{', '.join(by_id) or 'the offered ids'}"
            )
            continue
        if b.line_id in seen:
            problems.append(f"setting_bindings binds line {b.line_id} more than once")
            continue
        seen.add(b.line_id)
        unknown = [s for s in b.agents if s not in slugs]
        if unknown:
            problems.append(
                f"line {b.line_id} is bound to {', '.join(unknown)}, which is not an agent in "
                "this plan — bind only slugs from `agents`"
            )
        if not b.agents and not b.reason.strip():
            problems.append(
                f"line {b.line_id} is bound to no agent without a reason — say why no agent in "
                "this org does that work"
            )
        exact = resolve_reference(by_id[b.line_id].refs, agents, split=True).exact
        missing = [s for s in exact if s not in b.agents]
        if missing:
            problems.append(
                f"line {b.line_id} ({by_id[b.line_id].line!r}) names {', '.join(missing)} "
                "exactly; its binding must include them"
            )
    return problems


def bound_agents(
    brief: CompanyBrief, bindings: Sequence[SettingBinding]
) -> dict[str, tuple[str, ...]]:
    """Brief line text -> the agents the planner bound it to (only lines it bound)."""
    by_id = {b.line_id: b for b in bindings}
    return {
        sl.line: tuple(by_id[sl.id].agents) for sl in stated_setting_lines(brief) if sl.id in by_id
    }


def binding_reasons(brief: CompanyBrief, bindings: Sequence[SettingBinding]) -> dict[str, str]:
    """Brief line text -> the planner's reason, for lines it bound to no agent."""
    by_id = {b.line_id: b for b in bindings}
    return {
        sl.line: by_id[sl.id].reason
        for sl in stated_setting_lines(brief)
        if sl.id in by_id and not by_id[sl.id].agents
    }


def describe_bindings(
    brief: CompanyBrief, agents: Sequence[AgentRef], bindings: Sequence[SettingBinding]
) -> list[str]:
    """One line per stated setting: which agents it reached, and whether by planner or by name."""
    by_id = {b.line_id: b for b in bindings}
    out: list[str] = []
    for sl in stated_setting_lines(brief):
        head = f"{sl.id} {sl.line!r} → "
        if (b := by_id.get(sl.id)) is not None:
            target = ", ".join(b.agents) if b.agents else f"nothing: {b.reason.strip()}"
            out.append(f"{head}{target} (bound by planner)")
            continue
        resolution = resolve_reference(sl.refs, agents, split=True)
        issues = resolution_issues(sl.line, resolution, agents)
        if resolution.matched:
            target = ", ".join(resolution.matched)
            if issues:
                target += " (and " + "; ".join(i.detail.split(" — ")[0] for i in issues) + ")"
        else:
            target = "nothing: " + "; ".join(i.detail.split(" — ")[0] for i in issues)
        out.append(f"{head}{target} (by name)")
    return out
