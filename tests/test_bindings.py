"""Planner-recorded setting bindings (feature 031, ADR-049).

Contract clauses from ``specs/031-planner-setting-bindings/contracts/setting-bindings.md``. No
API calls: the planner's reply is a fixed payload fed through the real ``complete_json`` loop.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from paperclip_blueprints.generators.client import GenerationError, LLMClient
from paperclip_blueprints.generators.org import generate_org_plan
from paperclip_blueprints.models.company import CompanyDefinition
from paperclip_blueprints.models.input import CompanyBrief
from paperclip_blueprints.models.org_plan import AgentStub, SettingBinding
from paperclip_blueprints.renderers.bindings import (
    binding_problems,
    describe_bindings,
    stated_setting_lines,
)
from test_models import _brief_kwargs, _company_kwargs

_ADAPTER = [
    "Writing and editing → claudelocal on the stronger model",
    "CEO → balanced",
    "We may route some workers elsewhere later",  # a note: no id
    "Cover art → codexlocal",
]
_RUN = ["Editor: max turns 12"]


def _brief(**kw: Any) -> CompanyBrief:
    kw.setdefault("adapter_preferences", _ADAPTER)
    kw.setdefault("run_policy_preferences", _RUN)
    return CompanyBrief(**_brief_kwargs(**kw))


def _stub(slug: str, title: str, reports_to: str | None = "managing-editor") -> AgentStub:
    return AgentStub(slug=slug, name=title, title=title, reports_to=reports_to, skills=["s"])


_ORG = [
    _stub("managing-editor", "Managing Editor", reports_to=None),
    _stub("staff-writer", "Staff Writer"),
    _stub("copy-editor", "Copy Editor"),
    _stub("cover-designer", "Cover Designer"),
]


def test_c1_setting_lines_get_stable_ids_and_notes_get_none() -> None:
    lines = stated_setting_lines(_brief())
    assert [(sl.id, sl.line) for sl in lines] == [
        ("10.1", _ADAPTER[0]),
        ("10.2", _ADAPTER[1]),
        ("10.4", _ADAPTER[3]),
        ("12.1", _RUN[0]),
    ]
    assert lines[0].refs == "Writing and editing"
    assert lines[3].refs == "Editor"


def test_c1_a_brief_without_settings_has_no_lines() -> None:
    assert stated_setting_lines(CompanyBrief(**_brief_kwargs())) == []


def _b(line_id: str, agents: list[str], reason: str = "") -> SettingBinding:
    return SettingBinding(line_id=line_id, agents=agents, reason=reason)


_GOOD = [
    _b("10.1", ["staff-writer", "copy-editor"]),
    _b("10.2", ["managing-editor"]),
    _b("10.4", ["cover-designer"]),
    _b("12.1", ["copy-editor"]),
]


def test_c2_a_sound_binding_has_no_problems() -> None:
    assert binding_problems(_ORG, stated_setting_lines(_brief()), _GOOD) == []


@pytest.mark.parametrize(
    ("bindings", "fragment"),
    [
        (_GOOD + [_b("10.9", ["staff-writer"])], "10.9"),  # unknown id
        (_GOOD + [_b("10.1", ["copy-editor"])], "more than once"),  # duplicate id
        ([_b("10.1", ["ghost"])], "ghost"),  # slug not in the plan
        ([_b("10.2", ["staff-writer"])], "managing-editor"),  # drops the exactly-named CEO
        ([_b("10.4", [])], "reason"),  # empty without a reason
    ],
)
def test_c2_unsound_bindings_are_named(bindings: list[SettingBinding], fragment: str) -> None:
    problems = binding_problems(_ORG, stated_setting_lines(_brief()), bindings)
    assert problems and any(fragment in p for p in problems), problems


def test_c2_an_empty_binding_with_a_reason_is_sound() -> None:
    bindings = [_b("10.4", [], reason="no role in this org makes cover art")]
    assert binding_problems(_ORG, stated_setting_lines(_brief()), bindings) == []


def test_c2_an_unbound_line_is_not_a_problem() -> None:
    """It falls back to name resolution and is printed as such (C4)."""
    assert binding_problems(_ORG, stated_setting_lines(_brief()), []) == []


# --- the planner call re-samples an unsound binding (C3) ---------------------


def _plan_payload(bindings: list[dict[str, Any]]) -> str:
    agents = [s.model_dump() for s in _ORG]
    body = {"agents": agents, "projects": [], "tasks": [], "setting_bindings": bindings}
    return "```json\n" + json.dumps(body) + "\n```"


def _company() -> CompanyDefinition:
    return CompanyDefinition(**_company_kwargs())


def test_c3_an_unsound_binding_is_resampled_with_the_reason() -> None:
    replies = [
        _plan_payload([{"line_id": "10.2", "agents": ["staff-writer"], "reason": ""}]),
        _plan_payload([b.model_dump() for b in _GOOD]),
    ]
    prompts: list[str] = []

    def transport(**kw: Any) -> str:
        prompts.append(str(kw["user"]))
        return replies[len(prompts) - 1]

    plan = generate_org_plan(_brief(), _company(), LLMClient(_invoke=transport))
    assert len(prompts) == 2
    assert "managing-editor" in prompts[1]  # the reason was fed back
    assert {b.line_id for b in plan.setting_bindings} == {"10.1", "10.2", "10.4", "12.1"}


def test_c3_the_prompt_lists_the_lines_only_when_there_are_any() -> None:
    seen: list[str] = []

    def transport(**kw: Any) -> str:
        seen.append(str(kw["user"]))
        return _plan_payload([b.model_dump() for b in _GOOD])

    generate_org_plan(_brief(), _company(), LLMClient(_invoke=transport))
    assert "`10.1`" in seen[0] and "`12.1`" in seen[0]
    assert "We may route" not in seen[0]  # notes are not offered for binding

    generate_org_plan(CompanyBrief(**_brief_kwargs()), _company(), LLMClient(_invoke=transport))
    assert "setting_bindings" not in seen[1]


def test_c3_persistent_unsound_bindings_fail_the_plan() -> None:
    bad = _plan_payload([{"line_id": "10.1", "agents": ["ghost"], "reason": ""}])
    with pytest.raises(GenerationError):
        generate_org_plan(_brief(), _company(), LLMClient(_invoke=lambda **kw: bad))


# --- what generate prints (C4) -----------------------------------------------


def test_c4_every_setting_line_is_described_with_its_source() -> None:
    lines = describe_bindings(_brief(), _ORG, _GOOD[:3])
    assert lines == [
        "10.1 'Writing and editing → claudelocal on the stronger model' → staff-writer, "
        "copy-editor (bound by planner)",
        "10.2 'CEO → balanced' → managing-editor (bound by planner)",
        "10.4 'Cover art → codexlocal' → cover-designer (bound by planner)",
        "12.1 'Editor: max turns 12' → nothing: 'Editor' could mean any of managing-editor, "
        "copy-editor (by name)",
    ]


def test_c4_an_empty_binding_prints_its_reason() -> None:
    lines = describe_bindings(_brief(), _ORG, [_b("10.4", [], reason="no cover role")])
    assert "10.4 'Cover art → codexlocal' → nothing: no cover role (bound by planner)" in lines


# --- bindings reach the render and the settings check (C5) --------------------

from pathlib import Path  # noqa: E402

from paperclip_blueprints.config import AGENT_BALANCED_MODEL, AGENT_TOP_TIER_MODEL  # noqa: E402
from paperclip_blueprints.renderers.bundle import write_bundle  # noqa: E402
from paperclip_blueprints.renderers.render import render_files  # noqa: E402
from paperclip_blueprints.validators.settings_coverage import check_settings  # noqa: E402
from test_settings_coverage import _crew_config, _edit_yaml  # noqa: E402

_CREW_BINDINGS = [
    _b("10.1", ["writer", "editor"]),
    _b("10.2", ["managing-editor"]),
    _b("10.4", ["illustrator"]),
    _b("12.1", ["editor"]),
]


def _bound_config(bindings: list[SettingBinding]):  # noqa: ANN202
    config = _crew_config(_brief())
    return config.model_copy(update={"setting_bindings": bindings})


def test_c5_a_bound_line_lands_on_the_agents_the_planner_named() -> None:
    import re as _re

    warnings: list[str] = []
    y = render_files(_bound_config(_CREW_BINDINGS), warn=warnings.append)[".paperclip.yaml"]

    def block(slug: str) -> str:
        m = _re.search(rf"\n  {slug}:\n((?:    .*\n)+)", y)
        assert m is not None
        return m.group(1)

    assert AGENT_TOP_TIER_MODEL in block("writer") and AGENT_TOP_TIER_MODEL in block("editor")
    assert AGENT_BALANCED_MODEL in block("managing-editor")
    assert "codex_local" in block("illustrator")
    assert "maxTurnsPerRun: 12" in block("editor")
    assert not any("names no agent" in w or "could mean" in w for w in warnings), warnings


def test_c5_an_empty_binding_is_reported_with_the_planners_reason(tmp_path: Path) -> None:
    bindings = [*_CREW_BINDINGS[:2], _b("10.4", [], reason="no cover role"), _CREW_BINDINGS[3]]
    config = _bound_config(bindings)
    warnings: list[str] = []
    files = render_files(config, warn=warnings.append)
    assert any("no cover role" in w for w in warnings)
    findings = check_settings(write_bundle(files, tmp_path / "b"), config.brief, bindings)
    findings = [f for f in findings if f.reason != "note"]
    assert [(f.line, f.reason, f.severity) for f in findings] == [
        ("Cover art → codexlocal", "no-agent", "fail")
    ]
    assert "no cover role" in findings[0].detail


def test_c5_the_check_verifies_bound_agents_and_catches_a_corruption(tmp_path: Path) -> None:
    config = _bound_config(_CREW_BINDINGS)
    bundle = write_bundle(render_files(config), tmp_path / "b")
    assert [f.reason for f in check_settings(bundle, config.brief, _CREW_BINDINGS)] == ["note"]
    _edit_yaml(bundle, "editor", AGENT_TOP_TIER_MODEL, AGENT_BALANCED_MODEL)
    findings = [
        f for f in check_settings(bundle, config.brief, _CREW_BINDINGS) if f.reason != "note"
    ]
    assert [(f.agent, f.reason) for f in findings] == [("editor", "mismatch")]


def test_c5_without_bindings_the_check_reads_names_as_before(tmp_path: Path) -> None:
    config = _bound_config(_CREW_BINDINGS)
    bundle = write_bundle(render_files(config), tmp_path / "b")
    # Unbound, "Writing and editing" names nobody — exactly feature 029's behaviour.
    reasons = {f.reason for f in check_settings(bundle, config.brief)}
    assert "no-agent" in reasons


def test_c3_bindings_survive_project_slug_normalisation() -> None:
    """The plan is rebuilt to re-key project slugs; that rebuild must not drop the bindings."""
    body = json.loads(_plan_payload([b.model_dump() for b in _GOOD]).strip("`json\n"))
    body["projects"] = [{"slug": "x", "name": "Launch Plan", "owner": "staff-writer"}]
    reply = "```json\n" + json.dumps(body) + "\n```"
    plan = generate_org_plan(_brief(), _company(), LLMClient(_invoke=lambda **kw: reply))
    assert plan.projects[0].slug == "launch-plan"
    assert len(plan.setting_bindings) == 4
