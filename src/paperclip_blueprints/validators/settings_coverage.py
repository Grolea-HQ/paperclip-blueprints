"""Settings coverage: every stated per-agent setting landed, or is reported (feature 029, ADR-047).

A post-generation coverage report for settings rather than prose: the brief's section 10 adapter
preferences and section 12 run-policy overrides each state a value for named agents, and this check
confirms the value is in the written ``.paperclip.yaml``.

**It reads the written bundle, not the render.** Agent identities come from ``.paperclip.yaml``
(slug, role) and each ``agents/<slug>/AGENTS.md`` frontmatter (name, title); values come from
``.paperclip.yaml``; expected values come from the brief line and the config constants. Nothing is
read from ``CompanyConfig`` or from the resolution the renderer computed — the warnings that
existed before this check were emitted by the same code that decided what to carry, so a defect in
that code silenced its own report. What *is* shared is the reference resolver: which agent a line
names is the contract, not a computation the check could legitimately do differently.

Never raises on a finding. Severity is per reason: ``no-agent``, ``ambiguous`` and ``mismatch``
fail (the CLI exits non-zero); ``overridden``, ``note`` and ``cadence-day`` warn. Section 7's
stated days of the month (feature 030) join as ``cadence-day`` warnings: they are read from prose,
so they report and never gate.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from ..config import (
    ADAPTER_CLAUDE_LOCAL,
    ADAPTER_CODEX_LOCAL,
    ADAPTER_HERMES_LOCAL,
    ADAPTER_OPENCODE_LOCAL,
    CODEX_MODEL,
)
from ..models.input import CompanyBrief
from ..models.org_plan import SettingBinding
from ..renderers.adapter import _TIER_MODEL, parse_adapter_line
from ..renderers.agent_refs import resolve_stated_line
from ..renderers.bindings import binding_reasons, bound_agents
from ..renderers.run_policy import parse_run_policy_line

_FAIL_REASONS = frozenset({"no-agent", "ambiguous", "mismatch"})
ABSENT = "absent"


@dataclass(frozen=True)
class SettingsFinding:
    """One stated setting that did not (wholly) land.

    Attributes:
        section: The brief section the line came from (10 or 12).
        line: The brief line verbatim.
        reason: ``no-agent`` | ``ambiguous`` | ``mismatch`` | ``overridden`` | ``note``.
        detail: Human-readable remainder (references, candidates, or the field compared).
        agent: The agent slug, when the finding concerns one agent.
        expected: For ``mismatch``: the stated value.
        found: For ``mismatch``: the value in ``.paperclip.yaml`` (``"absent"`` if missing).
    """

    section: int
    line: str
    reason: str
    detail: str
    agent: str | None = None
    expected: str | None = None
    found: str | None = None

    @property
    def severity(self) -> str:
        """``fail`` for a setting that did not land; ``warn`` for one that was not meant to."""
        return "fail" if self.reason in _FAIL_REASONS else "warn"

    @property
    def message(self) -> str:
        """One line for the CLI."""
        return f"section {self.section} line {self.line!r}: {self.detail}"


@dataclass(frozen=True)
class _FileAgent:
    """An agent as the written bundle states it."""

    slug: str
    title: str
    name: str
    role: str | None
    block: dict[str, Any]


def _frontmatter(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    _, _, rest = text.partition("---")
    head, sep, _ = rest.partition("\n---")
    return (YAML(typ="safe").load(head) or {}) if sep else {}


def read_bundle_agents(bundle_dir: Path) -> list[_FileAgent]:
    """The agents a written bundle declares, identified from its files alone."""
    data = YAML(typ="safe").load((bundle_dir / ".paperclip.yaml").read_text(encoding="utf-8"))
    agents: list[_FileAgent] = []
    for slug, block in ((data or {}).get("agents") or {}).items():
        fm = _frontmatter(bundle_dir / "agents" / str(slug) / "AGENTS.md")
        block = block or {}
        agents.append(
            _FileAgent(
                slug=str(slug),
                title=str(fm.get("title") or slug),
                name=str(fm.get("name") or slug),
                role=block.get("role"),
                block=block,
            )
        )
    return agents


def _found(block: dict[str, Any], path: tuple[str, ...]) -> str:
    node: Any = block
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return ABSENT
        node = node[key]
    return str(node).lower() if isinstance(node, bool) else str(node)


_MODEL = ("adapter", "config", "model")
_TYPE = ("adapter", "type")


def _adapter_fields(line: str) -> dict[tuple[str, ...], str] | None:
    parsed = parse_adapter_line(line)
    if parsed is None:
        return None
    if parsed.adapter_type == ADAPTER_CODEX_LOCAL:
        return {_TYPE: ADAPTER_CODEX_LOCAL, _MODEL: CODEX_MODEL}
    if parsed.adapter_type in (ADAPTER_HERMES_LOCAL, ADAPTER_OPENCODE_LOCAL):
        # No stated id means the adapter's own default: no model may be emitted at all.
        return {_TYPE: parsed.adapter_type, _MODEL: parsed.model_id or ABSENT}
    fields: dict[tuple[str, ...], str] = {_TYPE: ADAPTER_CLAUDE_LOCAL}
    if parsed.tier is not None:
        fields[_MODEL] = _TIER_MODEL[parsed.tier]
    return fields


def _run_fields(line: str) -> dict[tuple[str, ...], str]:
    _, ov = parse_run_policy_line(line)
    fields: dict[tuple[str, ...], str] = {}
    if ov.max_turns_per_run is not None:
        fields[("runPolicy", "maxTurnsPerRun")] = str(ov.max_turns_per_run)
    if ov.max_concurrent_runs is not None:
        fields[("runPolicy", "maxConcurrentRuns")] = str(ov.max_concurrent_runs)
    if ov.heartbeat_enabled is not None:
        fields[("runPolicy", "heartbeatEnabled")] = str(ov.heartbeat_enabled).lower()
    return fields


def _check_section(
    section: int,
    lines: Sequence[str],
    agents: list[_FileAgent],
    *,
    refs_of: Any,
    fields_of: Any,
    bound: Mapping[str, Sequence[str]],
    reasons: Mapping[str, str],
) -> list[SettingsFinding]:
    """Compare each line's stated fields with the written values, later line winning per field."""
    stated: list[tuple[str, tuple[str, ...], dict[tuple[str, ...], str]]] = []
    findings: list[SettingsFinding] = []
    for line in lines:
        fields = fields_of(line)
        if fields is None:
            findings.append(
                SettingsFinding(section, line, "note", "has no arrow — a note; nothing is carried")
            )
            continue
        matched, issues = resolve_stated_line(line, refs_of(line), agents, bound, reasons)
        for issue in issues:
            findings.append(SettingsFinding(section, line, issue.reason, issue.detail))
        stated.append((line, matched, fields))

    by_agent = {a.slug: a for a in agents}
    for i, (line, slugs, fields) in enumerate(stated):
        for slug in slugs:
            for path, expected in fields.items():
                found = _found(by_agent[slug].block, path)
                if found == expected:
                    continue
                governing = [
                    later
                    for later, later_slugs, later_fields in stated[i + 1 :]
                    if slug in later_slugs and later_fields.get(path) == found
                ]
                field = ".".join(path)
                if governing:
                    findings.append(
                        SettingsFinding(
                            section,
                            line,
                            "overridden",
                            f"{field} for {slug} is overridden by later line {governing[-1]!r}",
                            agent=slug,
                        )
                    )
                else:
                    findings.append(
                        SettingsFinding(
                            section,
                            line,
                            "mismatch",
                            f"did not land for {slug}: {field} should be {expected}, "
                            f".paperclip.yaml has {found}",
                            agent=slug,
                            expected=expected,
                            found=found,
                        )
                    )
                    break  # one finding per agent per line: the first field that missed
    return findings


def _adapter_refs(line: str) -> str:
    parsed = parse_adapter_line(line)
    return parsed.refs if parsed is not None else line


def _run_refs(line: str) -> str:
    return parse_run_policy_line(line)[0]


# Feature 030 / ADR-048: a day of the month stated in section 7 as "the 8th". Only "the <ordinal>"
# counts, so "3rd-party" and "our 2nd editor" are not read as dates. Prose is read here, so these
# findings warn and never gate.
_STATED_DAY_RE = re.compile(r"\bthe\s+([0-9]{1,2})(st|nd|rd|th)\b", re.IGNORECASE)


def _routine_month_days(bundle_dir: Path) -> tuple[set[int], bool]:
    """Days of the month some routine fires on every month, and whether one fires daily."""
    data = YAML(typ="safe").load((bundle_dir / ".paperclip.yaml").read_text(encoding="utf-8"))
    days: set[int] = set()
    daily = False
    for routine in ((data or {}).get("routines") or {}).values():
        for trigger in (routine or {}).get("triggers") or []:
            fields = str((trigger or {}).get("cronExpression", "")).split()
            if len(fields) != 5:
                continue
            dom, _, dow = fields[2], fields[3], fields[4]
            if dom == "*":
                daily = daily or dow == "*"
                continue
            days.update(int(d) for d in dom.split(",") if d.isdigit())
    return days, daily


def _check_stated_days(bundle_dir: Path, brief: CompanyBrief) -> list[SettingsFinding]:
    notes = brief.use_case_notes or ""
    stated = [
        (int(m.group(1)), m.group(0))
        for m in _STATED_DAY_RE.finditer(notes)
        if 1 <= int(m.group(1)) <= 31
    ]
    if not stated:
        return []
    days, daily = _routine_month_days(bundle_dir)
    if daily:
        return []
    findings: list[SettingsFinding] = []
    seen: set[int] = set()
    for day, text in stated:
        if day in days or day in seen:
            continue
        seen.add(day)
        findings.append(
            SettingsFinding(
                7,
                text,
                "cadence-day",
                f"section 7 states {text.split()[-1]!r}, but no routine fires on day {day} of "
                "the month — check the schedule the stated cadence produced",
            )
        )
    return findings


def check_settings(
    bundle_dir: str | Path,
    brief: CompanyBrief,
    bindings: Sequence[SettingBinding] = (),
) -> list[SettingsFinding]:
    """Report every section 10/12 setting the written bundle does not carry.

    Args:
        bundle_dir: A written bundle directory (``.paperclip.yaml`` + ``agents/``).
        brief: The brief the bundle was generated from (lines are brief-validated).
        bindings: The planner's setting bindings (feature 031). Which agents a line means is the
            stated contract, so a bound line is checked against the agents it was bound to;
            whether their values landed is still read from the files alone.

    Returns:
        Findings in brief order (section 10, then 12, then section 7's stated days); empty when
        every stated setting landed.
    """
    root = Path(bundle_dir)
    agents = read_bundle_agents(root)
    bound = bound_agents(brief, bindings)
    reasons = binding_reasons(brief, bindings)
    return (
        _check_section(
            10,
            brief.adapter_preferences or [],
            agents,
            refs_of=_adapter_refs,
            fields_of=_adapter_fields,
            bound=bound,
            reasons=reasons,
        )
        + _check_section(
            12,
            brief.run_policy_preferences or [],
            agents,
            refs_of=_run_refs,
            fields_of=_run_fields,
            bound=bound,
            reasons=reasons,
        )
        + _check_stated_days(root, brief)
    )
