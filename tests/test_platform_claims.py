"""Tests for the platform-behaviour advisories (``renderers/platform_claims.py``, ADR-052).

Each advisory is paired with the nearest text or configuration that must NOT raise it: a
check that fires on everything would pass a "fires on the bad case" test just as well.
"""

from __future__ import annotations

import pytest

from paperclip_blueprints.generators.client import LLMClient
from paperclip_blueprints.models.input import parse_brief
from paperclip_blueprints.renderers.adapter import AdapterChoice
from paperclip_blueprints.renderers.bundle import generate_bundle_full
from paperclip_blueprints.renderers.platform_claims import (
    heartbeat_import_advisories,
    prose_claim_advisories,
    prose_claims,
    unpriced_budget_advisories,
)
from paperclip_blueprints.renderers.render import render_files
from paperclip_blueprints.renderers.run_policy import RunPolicy
from test_cli import _dispatch_full
from test_models import VALID_BRIEF


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("To hand off, @-mention the editor to wake them.", ["mention_starts_run"]),
        ("A mention triggers the reviewer's next run.", ["mention_starts_run"]),
        ("Wake the analyst by mentioning them in a comment.", ["mention_starts_run"]),
        ("Break the work into sub-sub-tasks for each file.", ["deep_task_tree"]),
        ("Create a grandchild task per chapter.", ["deep_task_tree"]),
        ("When finished, PATCH the issue status to done.", ["status_by_request"]),
    ],
)
def test_a_false_statement_of_platform_behaviour_is_found(text, expected) -> None:
    assert prose_claims(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "An @-mention does not wake an agent; assign the task instead.",
        "Never rely on a mention to start a run.",
        "Mention the source in the citation line.",
        "The trigger for this skill is a new release candidate.",
        "Split the work into subtasks, one per file.",
        "Report status to the CEO in the weekly summary.",
        "Apply the patch and note its status in the changelog.",
        "A mention is a courtesy. The assigned task is what wakes the agent.",
    ],
)
def test_the_correct_or_unrelated_statement_is_not_a_claim(text) -> None:
    assert prose_claims(text) == []


def test_prose_advisories_cover_agent_read_files_only_and_name_the_file() -> None:
    claim = "Mention the editor to wake them."
    files = {
        "agents/ceo/AGENTS.md": claim,
        "skills/review/SKILL.md": "Nothing to see.",
        "OPERATIONS.md": claim,
        "README.md": claim,
        "COMPANY.md": claim,
    }

    messages = prose_claim_advisories(files)

    assert [m.split(" ", 1)[0] for m in messages] == ["OPERATIONS.md", "agents/ceo/AGENTS.md"]
    assert all("does not start a run" in m for m in messages)


def test_no_claim_pattern_matches_text_the_templates_emit_on_their_own() -> None:
    """A pattern matching template text could never be cleared by writing a job again."""
    config = generate_bundle_full(parse_brief(VALID_BRIEF), LLMClient(_invoke=_dispatch_full))

    files = render_files(config)

    assert len(files) > 10
    assert prose_claim_advisories(files) == []


def test_a_budgeted_agent_on_a_provider_routed_adapter_is_named() -> None:
    adapters = {
        "ceo": AdapterChoice("claude_local", "claude-opus-5"),
        "scout": AdapterChoice("hermes_local", None),
        "coder": AdapterChoice("opencode_local", "provider/model"),
        "intern": AdapterChoice("hermes_local", None),
    }
    budgets = {"ceo": 5000, "scout": 3000, "coder": 3000, "intern": 0}

    messages = unpriced_budget_advisories(adapters, budgets)

    assert [m.split("'")[1] for m in messages] == ["scout", "coder"]
    assert unpriced_budget_advisories(adapters, {}) == []


def test_only_a_heartbeat_stated_on_is_reported() -> None:
    policies = {
        "ceo": RunPolicy(max_turns_per_run=10, max_concurrent_runs=1, heartbeat_enabled=True),
        "writer": RunPolicy(max_turns_per_run=10, max_concurrent_runs=1, heartbeat_enabled=False),
        "editor": RunPolicy(max_turns_per_run=10, max_concurrent_runs=1),
    }

    messages = heartbeat_import_advisories(policies)

    assert len(messages) == 1 and "'ceo'" in messages[0]


def test_render_routes_the_advisories_to_the_warn_sink_without_changing_files() -> None:
    brief = parse_brief(
        VALID_BRIEF.replace(
            "CEO → claudelocal opus", "CEO → claudelocal opus\n- Engineer → hermeslocal"
        )
    )
    config = generate_bundle_full(brief, LLMClient(_invoke=_dispatch_full))
    warnings: list[str] = []

    with_sink = render_files(config, warn=warnings.append)

    assert with_sink == render_files(config)
    assert any("'engineer'" in w and "hermes_local" in w for w in warnings), warnings
