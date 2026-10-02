"""One agent-reference resolver for the brief's per-agent settings (feature 029, ADR-047).

Section 10 (adapter preferences) and section 12 (run-policy overrides) both name agents in the
operator's words, written before the planner has invented any slug. This module is the single
answer to "which agents does this reference name", so the two sections cannot drift apart and the
post-generation settings check reads names the same way the renderer did.

An agent's *references* are its slug, slugified title, slugified name, and Paperclip ``role`` when
set. Resolution, in order (``contracts/agent-references.md``):

R1. ``all <noun>`` / ``every <noun>`` — every agent with a reference containing the singular noun.
R2. Agents with a reference contained whole in the stated text; the most specific is kept.
R3. Otherwise the single agent with a reference containing the stated text.
R4. Otherwise, several such agents — **ambiguous**, nothing matched.
R5. Otherwise — **no match**.

No stemming, synonyms or inflection beyond R1's one trailing ``s``. A misfire here silently moves
an agent's model or caps, and nothing downstream could tell a wrong match from a right one, so a
reference that is not plainly one agent is reported rather than guessed. Uniqueness in R3 is what
keeps the convenient case (``writer`` → ``staff-writer``) from becoming the dangerous one
(``editor`` → the CEO ``managing-editor`` *and* the ``copy-editor``).

Pure and deterministic; matched slugs keep agent order.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from ..paperclip_slug import slugify_project_name


class AgentRef(Protocol):
    """The agent attributes the resolver reads. ``role`` is read with ``getattr`` (optional).

    Read-only, so frozen records (the settings check's file-derived agents) satisfy it too.
    """

    @property
    def slug(self) -> str: ...

    @property
    def title(self) -> str: ...

    @property
    def name(self) -> str: ...


_GROUP_RE = re.compile(r"^(?:all|every)\s+(.+)$", re.IGNORECASE)
_SPLIT_RE = re.compile(r"\s*,\s*|\s+and\s+", re.IGNORECASE)


@dataclass(frozen=True)
class Resolution:
    """The outcome of resolving one stated reference text.

    Attributes:
        matched: Slugs named, in agent order.
        ambiguous: ``(part, candidate slugs)`` for each part that named several agents (R4).
        unmatched: Parts that named no agent (R5), as written.
    """

    matched: tuple[str, ...] = ()
    ambiguous: tuple[tuple[str, tuple[str, ...]], ...] = ()
    unmatched: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """True when something matched and no part was ambiguous or unmatched."""
        return bool(self.matched) and not self.ambiguous and not self.unmatched


def agent_references(agent: AgentRef) -> list[str]:
    """The slugified references an agent can be named by (slug, title, name, role)."""
    refs = [agent.slug, slugify_project_name(agent.title), slugify_project_name(agent.name)]
    role = getattr(agent, "role", None)
    if role:
        refs.append(slugify_project_name(role))
    return [r for r in refs if r]


def _contains(haystack: str, needle: str) -> bool:
    """``needle`` appears as a whole hyphen-delimited run in ``haystack``."""
    return bool(needle) and f"-{needle}-" in f"-{haystack}-"


def _resolve_one(text: str, agents: Sequence[AgentRef]) -> Resolution:
    stated = slugify_project_name(text)
    if not stated:
        return Resolution(unmatched=(text,))

    if m := _GROUP_RE.match(text.strip()):
        noun = slugify_project_name(m.group(1))
        if noun.endswith("s"):
            noun = noun[:-1]
        group = tuple(
            a.slug for a in agents if any(_contains(r, noun) for r in agent_references(a))
        )
        return Resolution(matched=group) if group else Resolution(unmatched=(text,))

    # R2 — an agent reference contained whole in the stated text; drop nested (less specific).
    exact: list[tuple[str, str]] = []
    for a in agents:
        hits = [r for r in agent_references(a) if _contains(stated, r)]
        if hits:
            exact.append((a.slug, max(hits, key=len)))
    if exact:
        kept = tuple(
            slug
            for slug, ref in exact
            if not any(other != ref and _contains(other, ref) for _, other in exact)
        )
        return Resolution(matched=kept)

    # R3/R4 — the stated text contained in an agent's reference.
    containing = tuple(
        a.slug for a in agents if any(_contains(r, stated) for r in agent_references(a))
    )
    if len(containing) == 1:
        return Resolution(matched=containing)
    if containing:
        return Resolution(ambiguous=((text, containing),))
    return Resolution(unmatched=(text,))


def resolve_reference(text: str, agents: Sequence[AgentRef], *, split: bool = False) -> Resolution:
    """Resolve a stated agent reference to agent slugs.

    Args:
        text: The reference as the operator wrote it.
        agents: The agents to resolve against.
        split: When the whole text names no agent, resolve its comma / ``and`` separated parts
            independently (section 10 lists). A text that names an agent as a whole — a title
            containing "and", say — is never split.

    Returns:
        A :class:`Resolution`; matched slugs are de-duplicated and kept in agent order.
    """
    whole = _resolve_one(text, agents)
    if whole.matched or not split:
        return whole
    parts = [p.strip() for p in _SPLIT_RE.split(text) if p.strip()]
    if len(parts) <= 1:
        return whole
    results = [_resolve_one(p, agents) for p in parts]
    named = {s for r in results for s in r.matched}
    return Resolution(
        matched=tuple(a.slug for a in agents if a.slug in named),
        ambiguous=tuple(x for r in results for x in r.ambiguous),
        unmatched=tuple(x for r in results for x in r.unmatched),
    )


def describe_agents(agents: Sequence[AgentRef]) -> str:
    """A compact list of the names an operator can use, for "matched no agent" messages."""
    out = []
    for a in agents:
        role = getattr(a, "role", None)
        label = f"{a.slug} ({a.title}"
        label += f", role {role})" if role else ")"
        out.append(label)
    return ", ".join(out)


@dataclass(frozen=True)
class LineIssue:
    """Why a stated brief line (section 10 or 12) is not, or not wholly, carried.

    ``reason`` is one of ``no-agent``, ``ambiguous``, ``overridden``, ``note``; ``detail`` is the
    human-readable remainder (available references, candidates, or the overriding line).
    """

    line: str
    reason: str
    detail: str

    @property
    def message(self) -> str:
        """One line naming the brief line, the reason and its detail."""
        return f"{self.line!r}: {self.detail}"


def resolution_issues(
    line: str, resolution: Resolution, agents: Sequence[AgentRef]
) -> list[LineIssue]:
    """The issues a resolution raises for its line — one per ambiguous or unmatched part."""
    issues = [
        LineIssue(
            line,
            "ambiguous",
            f"{part!r} could mean any of {', '.join(cands)} — name one of them; nothing was "
            "set for this reference",
        )
        for part, cands in resolution.ambiguous
    ]
    issues += [
        LineIssue(
            line,
            "no-agent",
            f"{part!r} names no agent — nothing was set for it; agents are: "
            f"{describe_agents(agents)}",
        )
        for part in resolution.unmatched
    ]
    return issues
