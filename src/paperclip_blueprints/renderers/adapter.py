"""Per-agent model preference assignment (ADR-017, refining ADR-015).

Derives a portable ``(adapter type, model id)`` preference for each agent from its
role bucket — the same classifier the budget allocator uses. Pure and deterministic.

Only env-free, import-safe registered worker kinds are produced
(``claude_local``/``codex_local``); ``adapter.config.env`` (provider routing, base
URLs, credentials) and the instance's actual model availability are
operator-environment and are never produced here. Model ids are adjustable
preferences and are not validated by the importer for these worker kinds.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from ..config import (
    ADAPTER_CLAUDE_LOCAL,
    ADAPTER_CODEX_LOCAL,
    ADAPTER_HERMES_LOCAL,
    ADAPTER_OPENCODE_LOCAL,
    AGENT_BALANCED_MODEL,
    AGENT_TOP_TIER_MODEL,
    CODEX_MODEL,
)
from ..paperclip_slug import slugify_project_name
from .agent_refs import AgentRef, LineIssue, resolve_stated_line


@dataclass(frozen=True)
class AdapterChoice:
    """The portable per-agent preference: a worker-kind type and a model id.

    ``model`` is ``None`` only for ``hermes_local`` with no stated model: the adapter then runs
    Hermes's own configured default, and the bundle emits no ``adapter.config`` at all.
    """

    type: str
    model: str | None


# Role bucket (from ``render._role_bucket``) -> portable (adapter type, model id).
# Default to a single provider for out-of-the-box coherence: every role runs on
# ``claude_local`` — the owner/CEO on the top tier (it reasons over the whole
# company), every other role on the balanced tier (Sonnet, which is also strong at
# code). ``codex_local`` is a fully supported alternative worker, not the default
# (see ``CODEX_ALTERNATIVE``); flipping a role to it is a one-line change here.
#
# These are the BUNDLE-FACING model constants, never the ones selecting what this tool
# calls (ADR-045). The generated company runs somewhere else, on someone else's
# Paperclip instance; the two only look alike.
_BY_ROLE: dict[str, AdapterChoice] = {
    "owner": AdapterChoice(ADAPTER_CLAUDE_LOCAL, AGENT_TOP_TIER_MODEL),
    "manager": AdapterChoice(ADAPTER_CLAUDE_LOCAL, AGENT_BALANCED_MODEL),
    "engineering": AdapterChoice(ADAPTER_CLAUDE_LOCAL, AGENT_BALANCED_MODEL),
    "generic": AdapterChoice(ADAPTER_CLAUDE_LOCAL, AGENT_BALANCED_MODEL),
}

# Supported opt-in alternative worker kind (env-free, import-validated by S12).
# Not a default; assign it to a role by using it in ``_BY_ROLE`` above.
CODEX_ALTERNATIVE = AdapterChoice(ADAPTER_CODEX_LOCAL, CODEX_MODEL)


def cost_class(choice: AdapterChoice) -> str:
    """The budget cost class of an adapter choice (ADR-050): ``top`` on the top-tier model.

    Anything else — the balanced tier, and adapters whose model price this tool cannot know
    (codex, hermes, opencode) — is ``balanced``.
    """
    return "top" if choice.model == AGENT_TOP_TIER_MODEL else "balanced"


def assign_adapters(
    role_by_slug: dict[str, str], stated: Mapping[str, AdapterLine] | None = None
) -> dict[str, AdapterChoice]:
    """Map each agent's role bucket to its portable ``(type, model)`` preference.

    Args:
        role_by_slug: agent slug -> role bucket
            ("owner" | "manager" | "engineering" | "generic").
        stated: slug -> the brief's governing section 10 setting for that agent (see
            :func:`resolve_adapter_preferences`), applied over the role default by
            :meth:`AdapterLine.apply`.

    Returns:
        slug -> :class:`AdapterChoice`, covering exactly the input agents. Every
        ``type`` is an env-free, import-safe worker kind; no ``env`` is produced.
    """
    lines = stated or {}
    result: dict[str, AdapterChoice] = {}
    for slug, bucket in role_by_slug.items():
        default = _BY_ROLE[bucket]
        line = lines.get(slug)
        result[slug] = line.apply(default) if line is not None else default
    return result


# --- section 10 line grammar (feature 029, ADR-047) ---------------------------
#
# A line with an arrow is a SETTING: agent references left, setting right. A line without one is
# a NOTE — never scanned for setting words, because the template invites free text and a note
# that mentions "opencode" or "opus" is not an instruction. Settings are read from an explicit
# vocabulary; anything a setting states that the bundle cannot carry is rejected at brief
# validation, before a paid call, rather than discovered afterwards.
#
# Bundle-facing ids only: this path ends in .paperclip.yaml, not in a call this tool makes
# (ADR-045). Carried adapters are registered built-ins the importer accepts with no
# adapter.config.env (ADR-017, ADR-047 amendment): claude_local and codex_local always,
# hermes_local with an optional provider/model, opencode_local only WITH one (the importer rejects
# opencode_local without a provider/model id). Manifest routing is instance environment — never
# carried.

Tier = Literal["top", "balanced"]
CarriedType = Literal["claude_local", "codex_local", "hermes_local", "opencode_local"]

_ARROWS = ("→", "->", "=>")
_TOP_WORDS = frozenset({"stronger", "strongest", "opus"})
_BALANCED_WORDS = frozenset({"balanced", "sonnet"})
_ADAPTER_WORDS: dict[CarriedType, frozenset[str]] = {
    "claude_local": frozenset({"claude", "claudelocal"}),
    "codex_local": frozenset({"codex", "codexlocal"}),
    "hermes_local": frozenset({"hermes", "hermeslocal"}),
    "opencode_local": frozenset({"opencode", "opencodelocal"}),
}
_NOT_CARRIED_WORDS = frozenset({"manifest"})
_TIER_MODEL: dict[Tier, str] = {"top": AGENT_TOP_TIER_MODEL, "balanced": AGENT_BALANCED_MODEL}
# A provider/model id as Hermes and OpenCode take it: something, a slash, something.
_MODEL_ID_RE = re.compile(r"(?<![\w/])[A-Za-z0-9][\w.:-]*/[\w.:/-]*\w")

CARRIED_VOCABULARY = (
    "a Claude tier (top tier / stronger / strongest / opus, or balanced / sonnet), optionally "
    "with claudelocal; or codexlocal; or hermeslocal with an optional provider/model id; or "
    "opencodelocal with a provider/model id"
)


@dataclass(frozen=True)
class AdapterLine:
    """One section 10 setting: who it names and what it states.

    Attributes:
        line: The brief line verbatim.
        refs: The agent-reference text left of the arrow.
        tier: The stated Claude tier, if any.
        adapter_type: The stated carried adapter type, if any.
        model_id: A stated provider/model id (Hermes and OpenCode only), if any.
    """

    line: str
    refs: str
    tier: Tier | None
    adapter_type: CarriedType | None
    model_id: str | None = None

    def apply(self, default: AdapterChoice) -> AdapterChoice:
        """The choice this setting produces over an agent's role default."""
        if self.adapter_type == ADAPTER_CODEX_LOCAL:
            return CODEX_ALTERNATIVE
        if self.adapter_type in (ADAPTER_HERMES_LOCAL, ADAPTER_OPENCODE_LOCAL):
            return AdapterChoice(self.adapter_type, self.model_id)
        model = _TIER_MODEL[self.tier] if self.tier is not None else default.model
        return AdapterChoice(ADAPTER_CLAUDE_LOCAL, model)


def _split_arrow(line: str) -> tuple[str, str] | None:
    hits = [(line.index(a), a) for a in _ARROWS if a in line]
    if not hits:
        return None
    pos, arrow = min(hits)
    return line[:pos], line[pos + len(arrow) :]


def parse_adapter_line(line: str) -> AdapterLine | None:
    """Parse one section 10 line.

    Returns:
        An :class:`AdapterLine` for a setting, or ``None`` for a note (no arrow).

    Raises:
        ValueError: The setting names Manifest routing, states nothing recognisable, names both
            tiers or two adapters, pairs a Claude tier with a non-Claude adapter, gives a
            provider/model id to an adapter that does not take one, states opencode without
            one, or names no agent reference before the arrow.
    """
    parts = _split_arrow(line)
    if parts is None:
        return None
    refs, setting = parts[0].strip(), parts[1]
    if not slugify_project_name(refs):
        raise ValueError(f"adapter preference {line!r} names no agent before the arrow")
    # The id is lifted out before the words are read: "anthropic/claude-sonnet-x" must not
    # read as the claude adapter on the balanced tier.
    ids = _MODEL_ID_RE.findall(setting)
    if len(ids) > 1:
        raise ValueError(f"adapter preference {line!r} states more than one provider/model id")
    model_id = ids[0] if ids else None
    words = slugify_project_name(_MODEL_ID_RE.sub(" ", setting)).split("-")
    joined = "-" + "-".join(words) + "-"

    if not_carried := sorted(_NOT_CARRIED_WORDS.intersection(words)):
        raise ValueError(
            f"adapter preference {line!r} names {', '.join(not_carried)} routing, which is "
            "provider configuration on the Paperclip instance and cannot ride in a bundle — "
            f"state {CARRIED_VOCABULARY}, or move it to a note line without an arrow"
        )
    tiers: set[Tier] = set()
    if _TOP_WORDS.intersection(words) or "-top-tier-" in joined:
        tiers.add("top")
    if _BALANCED_WORDS.intersection(words):
        tiers.add("balanced")
    if len(tiers) > 1:
        raise ValueError(f"adapter preference {line!r} names both the top and the balanced tier")
    tier = next(iter(tiers), None)

    named: list[CarriedType] = [
        t for t, vocab in _ADAPTER_WORDS.items() if vocab.intersection(words)
    ]
    if len(named) > 1:
        raise ValueError(f"adapter preference {line!r} names more than one adapter")
    adapter_type = named[0] if named else None

    if tier is not None and adapter_type not in (None, ADAPTER_CLAUDE_LOCAL):
        raise ValueError(
            f"adapter preference {line!r} pairs a Claude tier with {adapter_type} — the tier "
            "names a Claude model; state one or the other"
        )
    if model_id is not None and adapter_type not in (ADAPTER_HERMES_LOCAL, ADAPTER_OPENCODE_LOCAL):
        raise ValueError(
            f"adapter preference {line!r} states the model id {model_id!r}, which only "
            "hermeslocal and opencodelocal take — for Claude state a tier"
        )
    if adapter_type == ADAPTER_OPENCODE_LOCAL and model_id is None:
        raise ValueError(
            f"adapter preference {line!r} names opencodelocal without a provider/model id — "
            "the importer rejects opencode_local without one (e.g. 'opencodelocal provider/model')"
        )
    if tier is None and adapter_type is None:
        raise ValueError(
            f"adapter preference {line!r} states no setting this tool carries — state "
            f"{CARRIED_VOCABULARY}"
        )
    return AdapterLine(
        line=line, refs=refs, tier=tier, adapter_type=adapter_type, model_id=model_id
    )


def resolve_adapter_preferences(
    preferences: Sequence[str] | None,
    agents: Sequence[AgentRef],
    bound: Mapping[str, Sequence[str]] | None = None,
    reasons: Mapping[str, str] | None = None,
) -> tuple[dict[str, AdapterLine], list[LineIssue]]:
    """Resolve the brief's section 10 lines to the setting governing each named agent.

    Lines are assumed brief-validated (:func:`parse_adapter_line` raised nothing). A line the
    planner bound (``bound``, feature 031) reaches those agents; any other resolves by name through
    :func:`~.agent_refs.resolve_reference` (lists split on commas and "and"). A later line naming
    the same agent wins.

    Returns:
        ``(stated, issues)`` — ``stated`` maps slug -> governing :class:`AdapterLine`;
        ``issues`` lists every line not wholly carried, each with exactly one reason:
        ``note``, ``no-agent``, ``ambiguous``, or ``overridden``.
    """
    if not preferences:
        return {}, []
    stated: dict[str, AdapterLine] = {}
    issues: list[LineIssue] = []
    for line in preferences:
        parsed = parse_adapter_line(line)
        if parsed is None:
            issues.append(
                LineIssue(line, "note", "has no arrow, so it is a note — no setting is carried")
            )
            continue
        matched, line_issues = resolve_stated_line(line, parsed.refs, agents, bound, reasons)
        issues += line_issues
        for slug in matched:
            if (earlier := stated.get(slug)) is not None and earlier.line != line:
                issues.append(
                    LineIssue(
                        earlier.line, "overridden", f"overridden for {slug} by later line {line!r}"
                    )
                )
            stated[slug] = parsed
    return stated, issues
