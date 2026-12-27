"""Unit tests for the per-agent model-preference assigner (ADR-017, contract A1-A7)."""

import re
from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import ValidationError

from paperclip_blueprints.config import (
    AGENT_BALANCED_MODEL,
    AGENT_TOP_TIER_MODEL,
    PORTABLE_ADAPTER_TYPES,
)
from paperclip_blueprints.models.input import CompanyBrief
from paperclip_blueprints.models.output import CompanyConfig
from paperclip_blueprints.renderers.adapter import (
    CODEX_ALTERNATIVE,
    AdapterChoice,
    assign_adapters,
    parse_adapter_line,
    resolve_adapter_preferences,
)
from paperclip_blueprints.renderers.render import render_files
from paperclip_blueprints.renderers.run_policy import parse_run_policy_preferences
from test_models import _brief_kwargs, _full_config_kwargs


@dataclass
class _Ag:
    """Minimal agent stand-in — the resolver reads only slug/title/name/role."""

    slug: str
    title: str
    name: str
    role: str | None = None


def test_owner_gets_claude_local_opus() -> None:
    out = assign_adapters({"ceo": "owner"})
    assert out["ceo"] == AdapterChoice("claude_local", AGENT_TOP_TIER_MODEL)


def test_non_owner_roles_get_claude_local_sonnet() -> None:
    # Default: every non-owner role runs on claude_local/Sonnet — a single provider
    # out of the box (engineering included; Sonnet is strong at code).
    out = assign_adapters({"mgr": "manager", "gen": "generic", "eng": "engineering"})
    assert out["mgr"] == AdapterChoice("claude_local", AGENT_BALANCED_MODEL)
    assert out["gen"] == AdapterChoice("claude_local", AGENT_BALANCED_MODEL)
    assert out["eng"] == AdapterChoice("claude_local", AGENT_BALANCED_MODEL)


def test_every_default_choice_is_claude_local() -> None:
    out = assign_adapters({"a": "owner", "b": "manager", "c": "engineering", "d": "generic"})
    assert {c.type for c in out.values()} == {"claude_local"}


def test_codex_is_a_supported_alternative_worker() -> None:
    # codex_local stays first-class: env-free, in the import-safe allowlist, ready
    # to opt into by assigning CODEX_ALTERNATIVE to a role (one-line change).
    from paperclip_blueprints.renderers.adapter import CODEX_ALTERNATIVE

    assert CODEX_ALTERNATIVE == AdapterChoice("codex_local", "gpt-5.3-codex")
    assert CODEX_ALTERNATIVE.type in PORTABLE_ADAPTER_TYPES


def test_every_type_is_import_safe_and_no_env() -> None:
    roles = {"ceo": "owner", "mgr": "manager", "eng": "engineering", "ops": "generic"}
    out = assign_adapters(roles)
    for choice in out.values():
        assert choice.type in PORTABLE_ADAPTER_TYPES
        # AdapterChoice has only type + model — there is no env field at all.
        assert not hasattr(choice, "env")


def test_covers_exactly_the_input_agents() -> None:
    roles = {"a": "owner", "b": "manager", "c": "engineering"}
    assert set(assign_adapters(roles)) == set(roles)


def test_deterministic() -> None:
    roles = {"ceo": "owner", "eng": "engineering", "ops": "generic"}
    assert assign_adapters(roles) == assign_adapters(roles)


# --- section 10 preferences: land or are reported (feature 029, ADR-047) ------
#
# Contract clauses from specs/029-stated-settings-land/contracts/adapter-line-grammar.md.


def _resolve(lines: list[str], agents: list[_Ag]) -> tuple[dict[str, AdapterChoice], list]:
    stated, issues = resolve_adapter_preferences(lines, agents)
    roles = {a.slug: ("owner" if a.role == "ceo" else "generic") for a in agents}
    return assign_adapters(roles, stated), issues


_CREW = [
    _Ag("managing-editor", "Managing Editor", "Managing Editor", role="ceo"),
    _Ag("writer", "Writer", "Writer"),
    _Ag("editor", "Editor", "Editor"),
    _Ag("illustrator", "Illustrator", "Illustrator"),
]


def test_c2_1_a_listed_group_on_the_stronger_model_lands() -> None:
    out, issues = _resolve(["writer, editor → stronger model"], _CREW)
    assert out["writer"] == AdapterChoice("claude_local", AGENT_TOP_TIER_MODEL)
    assert out["editor"] == AdapterChoice("claude_local", AGENT_TOP_TIER_MODEL)
    assert out["illustrator"] == AdapterChoice("claude_local", AGENT_BALANCED_MODEL)
    assert issues == []


def test_c2_2_codex_adapter_type_lands() -> None:
    out, issues = _resolve(["illustrator → codexlocal"], _CREW)
    assert out["illustrator"] == CODEX_ALTERNATIVE
    assert issues == []


def test_c2_3_gerund_group_is_reported_not_dropped() -> None:
    line = "Writing and editing → claudelocal on the stronger model"
    out, issues = _resolve([line], _CREW)
    assert out["writer"].model == AGENT_BALANCED_MODEL  # nothing guessed
    assert [(i.line, i.reason) for i in issues] == [(line, "no-agent"), (line, "no-agent")]
    assert "writer (Writer)" in issues[0].detail


@pytest.mark.parametrize(
    "line",
    [
        "designer → manifest",  # R-A: Manifest routing is instance env, never carried
        "designer → opencode via manifest",  # R-A
        "designer → gpt",  # R-B nothing recognisable
        "designer → opus but sonnet when idle",  # R-C two tiers
        "designer → codex opus",  # R-D codex with a Claude tier
        "→ opus",  # R-E no reference
    ],
)
def test_c2_4_uncarriable_settings_are_rejected(line: str) -> None:
    with pytest.raises(ValueError):
        parse_adapter_line(line)


def test_hermes_is_carried_on_its_own_default_model() -> None:
    """ADR-047 amendment: hermes_local is a registered built-in the importer accepts by type
    alone; its model is optional (blank = Hermes's configured default) and its credentials live
    on the host, as claude_local's do. So the bundle carries the type and states no model."""
    out, issues = _resolve(["illustrator → hermeslocal"], _CREW)
    assert out["illustrator"] == AdapterChoice("hermes_local", None)
    assert issues == []


def test_hermes_carries_an_explicit_provider_model() -> None:
    out, _ = _resolve(["illustrator → hermeslocal openrouter/vendor-model-1"], _CREW)
    assert out["illustrator"] == AdapterChoice("hermes_local", "openrouter/vendor-model-1")


def test_opencode_is_carried_with_a_provider_model() -> None:
    out, issues = _resolve(["illustrator → opencodelocal provider-x/model-y"], _CREW)
    assert out["illustrator"] == AdapterChoice("opencode_local", "provider-x/model-y")
    assert issues == []


@pytest.mark.parametrize(
    "line",
    [
        "designer → opencodelocal",  # the importer rejects opencode_local without provider/model
        "designer → hermeslocal opus",  # a Claude tier names a Claude model, not a Hermes one
        "designer → claudelocal anthropic/some-model",  # explicit ids only for hermes/opencode
        "designer → codexlocal hermeslocal",  # two adapters
    ],
)
def test_adapter_type_combinations_the_bundle_cannot_carry_are_rejected(line: str) -> None:
    with pytest.raises(ValueError):
        parse_adapter_line(line)


def test_c2_4_brief_validation_rejects_before_generation() -> None:
    with pytest.raises(ValidationError, match="manifest"):
        CompanyBrief(**_brief_kwargs(adapter_preferences=["designer → manifest routing"]))


def test_c2_5_a_note_is_reported_not_rejected() -> None:
    note = "I have a coding plan, route opencode workers there"
    assert parse_adapter_line(note) is None
    CompanyBrief(**_brief_kwargs(adapter_preferences=[note]))  # does not raise
    out, issues = _resolve([note], _CREW)
    assert [(i.line, i.reason) for i in issues] == [(note, "note")]


def test_c2_6_ceo_by_role_on_its_default_tier_changes_nothing() -> None:
    with_line, issues = _resolve(["CEO → claudelocal opus"], _CREW)
    without, _ = _resolve([], _CREW)
    assert with_line == without
    assert issues == []


def test_ceo_by_role_can_be_moved_to_balanced() -> None:
    out, issues = _resolve(["CEO → balanced"], _CREW)
    assert out["managing-editor"] == AdapterChoice("claude_local", AGENT_BALANCED_MODEL)
    assert issues == []


def test_later_line_wins_and_the_earlier_is_reported_overridden() -> None:
    first, second = "writer → stronger", "writer → balanced"
    out, issues = _resolve([first, second], _CREW)
    assert out["writer"].model == AGENT_BALANCED_MODEL
    assert [(i.line, i.reason) for i in issues] == [(first, "overridden")]


def test_tier_vocabulary() -> None:
    assert parse_adapter_line("x → Opus-tier").tier == "top"  # type: ignore[union-attr]
    assert parse_adapter_line("x -> top tier").tier == "top"  # type: ignore[union-attr]
    assert parse_adapter_line("x => strongest").tier == "top"  # type: ignore[union-attr]
    assert parse_adapter_line("x → Sonnet-tier").tier == "balanced"  # type: ignore[union-attr]
    claude = parse_adapter_line("x → claude_local")
    assert claude is not None and claude.tier is None and claude.adapter_type == "claude_local"


def test_matches_by_title_when_slug_differs() -> None:
    out, issues = _resolve(["Senior Analyst → Opus-tier"], [_Ag("sa", "Senior Analyst", "Ana")])
    assert out["sa"].model == AGENT_TOP_TIER_MODEL and issues == []


def test_boundary_match_takes_the_most_specific_agent() -> None:
    agents = [_Ag("analyst", "Analyst", "Analyst"), _Ag("senior-analyst", "Senior Analyst", "SA")]
    out, _ = _resolve(["senior-analyst → Opus"], agents)
    assert out["senior-analyst"].model == AGENT_TOP_TIER_MODEL
    assert out["analyst"].model == AGENT_BALANCED_MODEL


def test_explicit_group_with_codex() -> None:
    agents = [_Ag("backend-engineer", "Backend Engineer", "B"), _Ag("qa", "QA Engineer", "Q")]
    out, issues = _resolve(["All engineers → codexlocal"], agents)
    assert out["backend-engineer"] == CODEX_ALTERNATIVE == out["qa"]
    assert issues == []


def test_no_preferences_returns_nothing() -> None:
    assert resolve_adapter_preferences(None, _CREW) == ({}, [])


def test_override_keeps_type_import_safe_and_no_env() -> None:
    out, _ = _resolve(["writer → opus", "illustrator → codex"], _CREW)
    for choice in out.values():
        assert choice.type in PORTABLE_ADAPTER_TYPES
        assert not hasattr(choice, "env")


# --- the template tells the truth (feature 029 US4) ---------------------------

_TEMPLATE = Path(__file__).resolve().parent.parent / "examples" / "input-template.md"


def _template_section(n: int) -> str:
    text = _TEMPLATE.read_text(encoding="utf-8")
    start = text.index(f"\n## {n}. ")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def _quoted_examples(section: str) -> list[str]:
    """Example lines: a list item that opens with a quoted line, or an ``e.g., "..."``."""
    return re.findall(r'(?m)(?:^- |e\.g\., )"([^"\n]+)"', section)


_TEMPLATE_ORG = [
    _Ag("chief", "Chief Executive", "Chief Executive", role="ceo"),
    _Ag("staff-writer", "Staff Writer", "Staff Writer"),
    _Ag("copy-editor", "Copy Editor", "Copy Editor"),
    _Ag("backend-engineer", "Backend Engineer", "Backend Engineer"),
    _Ag("qa-engineer", "QA Engineer", "QA Engineer"),
    _Ag("research-analyst", "Research Analyst", "Research Analyst"),
    _Ag("support-agent", "Support Agent", "Support Agent"),
]


def test_every_section_10_example_in_the_template_lands() -> None:
    examples = _quoted_examples(_template_section(10))
    assert len(examples) >= 4, examples
    for line in examples:
        parsed = parse_adapter_line(line)
        if parsed is None:
            continue  # a documented note example
        _, issues = resolve_adapter_preferences([line], _TEMPLATE_ORG)
        assert issues == [], (line, issues)


def test_every_section_12_example_in_the_template_lands() -> None:
    examples = _quoted_examples(_template_section(12))
    assert examples
    _, issues = parse_run_policy_preferences(examples, _TEMPLATE_ORG)
    assert issues == []


def test_section_10_states_only_the_defaults_the_code_emits() -> None:
    section = _template_section(10)
    assert not re.search(r"\b(?:Opus|Sonnet) \d", section)  # no model versions
    # The defaults paragraph promises only what the code emits (every agent on claude_local).
    defaults = section[section.index("**Defaults") : section.index("**One setting per line")]
    for word in ("hermes", "opencode", "codex", "manifest"):
        assert word not in defaults.lower(), word


# --- end-to-end through render_files → .paperclip.yaml ------------------------


def test_paperclip_yaml_honors_a_non_owner_opus_preference() -> None:
    brief = CompanyBrief(**_brief_kwargs(adapter_preferences=["CTO → Opus-tier"]))
    config = CompanyConfig(**_full_config_kwargs(brief=brief))
    y = render_files(config)[".paperclip.yaml"]
    # the CTO (a non-owner, Sonnet by default) now ships Opus in .paperclip.yaml
    cto_block = y[y.index("cto:") : y.index("cto:") + 160]
    assert AGENT_TOP_TIER_MODEL in cto_block


def test_unmatched_preference_warns_via_the_warn_sink() -> None:
    brief = CompanyBrief(**_brief_kwargs(adapter_preferences=["Nonexistent Role → Opus-tier"]))
    config = CompanyConfig(**_full_config_kwargs(brief=brief))
    warnings: list[str] = []
    render_files(config, warn=warnings.append)
    assert any("adapter preference" in w and "names no agent" in w for w in warnings)


# --- the two jobs are separated (feature 025) --------------------------------
#
# Contract clauses from specs/025-current-generation-model-defaults/contracts/model-defaults.md.


def test_the_bundle_facing_emission_reads_no_generation_time_constant() -> None:
    """C3.1, C3.2 (FR-003, SC-003).

    ``OPUS_MODEL``/``SONNET_MODEL`` select the model THIS TOOL CALLS; the ids emitted as a
    generated agent's ``adapter.config.model`` answer to the operator's Paperclip instance
    instead. One module reading both is how a single edit silently moved both.

    Read from the module SOURCE rather than by comparing values: the two pairs hold equal
    strings today, so any value assertion would pass whether or not the separation is
    respected, and would re-couple them besides. This assertion fails against the pre-change
    module, which is the evidence it asserts something (C3.2).
    """
    from pathlib import Path

    import paperclip_blueprints.renderers.adapter as adapter_mod

    source = Path(adapter_mod.__file__).read_text(encoding="utf-8")
    imports = source.split("from ..config import", 1)[1].split(")", 1)[0]
    for generation_time in ("OPUS_MODEL", "SONNET_MODEL", "CONTENT_MODEL", "STRUCTURAL_MODEL"):
        assert generation_time not in imports, (
            f"adapter.py imports {generation_time}, a generation-time constant: what a "
            f"generated bundle asserts would move whenever what this tool calls moves"
        )
