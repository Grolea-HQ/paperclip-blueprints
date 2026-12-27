"""Advisories for where a bundle meets platform behaviour it cannot control (ADR-052).

Three kinds of finding, all advisory. None blocks a write and none is part of
``validate_bundle``: each concerns behaviour of a running Paperclip instance, which a bundle
check can describe but not observe.

- **Prose claims.** Generated text an agent reads may state how the platform behaves. Three
  such statements are false on current releases: that mentioning an agent starts a run, that
  an agent can build a task tree deeper than parent and child, and that an agent sets its own
  task status by a status request.
- **Budget on a model the instance may not price.** Budget policies block unpriced usage by
  default, so a budgeted agent on a provider-routed adapter can be blocked outright.
- **A stated heartbeat that import switches off.** Import disables scheduled heartbeats, so a
  brief that states one on does not get it from the bundle alone.

The patterns are deliberately narrow, on the same reasoning as the schedule-mechanism terms
in ``validators.integrity``: a missed over-claim is a smaller defect than a warning that no
correct regeneration could clear. No pattern may match text a template emits
unconditionally; a test holds that line.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from .adapter import AdapterChoice
from .run_policy import RunPolicy

__all__ = [
    "heartbeat_import_advisories",
    "prose_claim_advisories",
    "prose_claims",
    "unpriced_budget_advisories",
]

# Files an agent reads at run time. README, COMPANY and the inventory are operator documents.
_AGENT_READ_SUFFIXES = ("AGENTS.md", "SOUL.md", "TOOLS.md", "SKILL.md", "TASK.md")
_AGENT_READ_FILES = frozenset({"OPERATIONS.md"})

_NEGATIONS = (
    "never",
    "not ",
    "n't",
    "no longer",
    "cannot",
    "without",
    "rather than",
    "instead of",
)

_MENTION = r"(?:@-?mention\w*|\bmention(?:s|ed|ing)?\b)"
_WAKE = r"\b(?:wake|wakes|waking|trigger|triggers|start a run|starts a run|start the run)\b"

# kind -> (pattern over one clause, what is true instead)
_CLAIMS: dict[str, tuple[re.Pattern[str], str]] = {
    "mention_starts_run": (
        re.compile(rf"{_MENTION}.*{_WAKE}|{_WAKE}.*{_MENTION}", re.IGNORECASE),
        "mentioning an agent does not start a run; work reaches an agent through an assigned "
        "task or a routine",
    ),
    "deep_task_tree": (
        re.compile(r"\bsub-?sub-?tasks?\b|\bgrandchild (?:task|issue)s?\b", re.IGNORECASE),
        "a task tree created by an agent stops at parent and child",
    ),
    "status_by_request": (
        re.compile(r"\bPATCH\b.*\bstatus\b|\bstatus\b.*\bPATCH\b"),
        "an agent on the native runner reports its status when it finishes or blocks, not by "
        "a status request",
    ),
}

_CLAUSE_SPLIT = re.compile(r"[.\n;:!?]|\s[—–-]{1,2}\s")


def prose_claims(text: str) -> list[str]:
    """Return the kinds of platform-behaviour claim ``text`` makes, sorted and deduplicated.

    Read clause by clause: a clause that states the behaviour and negates it ("an @-mention
    does not wake an agent") is the correct statement and is not a claim.
    """
    found: set[str] = set()
    for clause in _CLAUSE_SPLIT.split(text):
        low = clause.lower()
        if any(negation in low for negation in _NEGATIONS):
            continue
        for kind, (pattern, _truth) in _CLAIMS.items():
            if pattern.search(clause):
                found.add(kind)
    return sorted(found)


def prose_claim_advisories(files: Mapping[str, str]) -> list[str]:
    """One advisory per (file, claim) over the files an agent reads, in path order."""
    messages: list[str] = []
    for rel in sorted(files):
        if not (rel.endswith(_AGENT_READ_SUFFIXES) or rel in _AGENT_READ_FILES):
            continue
        for kind in prose_claims(files[rel]):
            messages.append(
                f"{rel} appears to state platform behaviour that does not hold: "
                f"{_CLAIMS[kind][1]} — check the wording"
            )
    return messages


# Adapters whose model is routed through a provider the instance may hold no price for.
_PROVIDER_ROUTED = frozenset({"hermes_local", "opencode_local"})


def unpriced_budget_advisories(
    adapters: Mapping[str, AdapterChoice], budgets: Mapping[str, int]
) -> list[str]:
    """Name each budgeted agent on a provider-routed adapter, in adapter order."""
    return [
        f"agent {slug!r} has a monthly budget and runs on {choice.type}: if the instance has "
        "no price for its model, the budget policy blocks the agent's usage by default — "
        "confirm the model is priced, or change the policy, after import"
        for slug, choice in adapters.items()
        if choice.type in _PROVIDER_ROUTED and budgets.get(slug)
    ]


def heartbeat_import_advisories(run_policies: Mapping[str, RunPolicy]) -> list[str]:
    """Name each agent whose stated heartbeat is on: import switches it off."""
    return [
        f"agent {slug!r} states its heartbeat on, but import disables scheduled heartbeats — "
        "enable it on the instance after import"
        for slug, policy in run_policies.items()
        if policy.heartbeat_enabled is True
    ]
