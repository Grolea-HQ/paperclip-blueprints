"""Settings-coverage check: stated section 10/12 settings land or are reported (feature 029).

Contract clauses from ``specs/029-stated-settings-land/contracts/settings-coverage.md``. Every test
writes a real bundle to disk and runs the check over the files — the check never sees the config
the bundle was rendered from, which is what lets the corruption cases prove it can fail (FR-010).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from paperclip_blueprints.config import AGENT_BALANCED_MODEL, AGENT_TOP_TIER_MODEL, CODEX_MODEL
from paperclip_blueprints.models.agent import AgentDefinition
from paperclip_blueprints.models.input import CompanyBrief, parse_brief
from paperclip_blueprints.models.output import CompanyConfig
from paperclip_blueprints.models.project import ProjectDefinition
from paperclip_blueprints.models.task import TaskDefinition
from paperclip_blueprints.renderers.bundle import write_bundle
from paperclip_blueprints.renderers.render import render_files
from paperclip_blueprints.validators.settings_coverage import check_settings
from test_models import _agent_kwargs, _brief_kwargs, _full_config_kwargs

_FIXTURE_BRIEF = Path(__file__).parent / "fixtures" / "brief_stated_settings.md"


def _agent(slug: str, title: str, **kw: Any) -> AgentDefinition:
    kw.setdefault("reports_to", "managing-editor")
    return AgentDefinition(**_agent_kwargs(slug=slug, name=title, title=title, **kw))


def _crew_config(brief: CompanyBrief) -> CompanyConfig:
    agents = [
        _agent("managing-editor", "Managing Editor", reports_to=None, role="ceo"),
        _agent("writer", "Writer"),
        _agent("editor", "Editor"),
        _agent("illustrator", "Illustrator"),
    ]
    return CompanyConfig(
        **_full_config_kwargs(
            brief=brief,
            agents=agents,
            projects=[
                ProjectDefinition(
                    slug="launch-v1",
                    name="Launch v1",
                    owner="writer",
                    summary="s",
                    success_condition="c",
                )
            ],
            tasks=[
                TaskDefinition(
                    slug="ship",
                    name="Ship",
                    project="launch-v1",
                    assignee="writer",
                    objective="o",
                    completion_criteria=["done"],
                )
            ],
        )
    )


_LANDING_ADAPTER = ["Writer, editor → stronger model", "Illustrator → codexlocal", "CEO → balanced"]
_LANDING_RUN = ["CEO: max concurrent 1, heartbeat off", "writer: max turns 12"]


def _write(tmp_path: Path, brief: CompanyBrief) -> Path:
    return write_bundle(render_files(_crew_config(brief)), tmp_path / "bundle")


def _landing_brief() -> CompanyBrief:
    return CompanyBrief(
        **_brief_kwargs(adapter_preferences=_LANDING_ADAPTER, run_policy_preferences=_LANDING_RUN)
    )


def _edit_yaml(bundle: Path, slug: str, old: str, new: str) -> None:
    """Replace ``old`` with ``new`` once, inside ``slug``'s block of the written .paperclip.yaml."""
    path = bundle / ".paperclip.yaml"
    text = path.read_text(encoding="utf-8")
    start = text.index(f"\n  {slug}:\n")
    end = re.search(r"\n  [a-z0-9-]+:\n|\n[a-z]", text[start + 1 :])
    stop = start + 1 + end.start() if end else len(text)
    block = text[start:stop]
    assert old in block, f"{old!r} not in {slug}'s block"
    path.write_text(text[:start] + block.replace(old, new, 1) + text[stop:], encoding="utf-8")


def test_c3_1_every_stated_setting_landed_yields_no_findings(tmp_path: Path) -> None:
    assert check_settings(_write(tmp_path, _landing_brief()), _landing_brief()) == []


@pytest.mark.parametrize(
    ("slug", "old", "new", "line"),
    [
        ("writer", AGENT_TOP_TIER_MODEL, AGENT_BALANCED_MODEL, _LANDING_ADAPTER[0]),
        ("illustrator", "codex_local", "claude_local", _LANDING_ADAPTER[1]),
        ("illustrator", CODEX_MODEL, AGENT_BALANCED_MODEL, _LANDING_ADAPTER[1]),
        ("managing-editor", AGENT_BALANCED_MODEL, AGENT_TOP_TIER_MODEL, _LANDING_ADAPTER[2]),
        ("writer", "maxTurnsPerRun: 12", "maxTurnsPerRun: 30", _LANDING_RUN[1]),
        ("managing-editor", "maxConcurrentRuns: 1", "maxConcurrentRuns: 2", _LANDING_RUN[0]),
        ("managing-editor", "heartbeatEnabled: false", "heartbeatEnabled: true", _LANDING_RUN[0]),
    ],
)
def test_c3_2_a_corrupted_value_is_exactly_one_mismatch(
    tmp_path: Path, slug: str, old: str, new: str, line: str
) -> None:
    brief = _landing_brief()
    bundle = _write(tmp_path, brief)
    _edit_yaml(bundle, slug, old, new)
    findings = check_settings(bundle, brief)
    assert [(f.line, f.agent, f.reason, f.severity) for f in findings] == [
        (line, slug, "mismatch", "fail")
    ]


@pytest.mark.parametrize("block", ["adapter", "runPolicy"])
def test_c3_2_a_deleted_block_is_reported_absent(tmp_path: Path, block: str) -> None:
    brief = _landing_brief()
    bundle = _write(tmp_path, brief)
    path = bundle / ".paperclip.yaml"
    text = path.read_text(encoding="utf-8")
    start = text.index("\n  writer:\n")
    pattern = re.compile(rf"\n    {block}:\n(?:      .*\n)+")
    m = pattern.search(text, start)
    assert m is not None
    path.write_text(text[: m.start()] + "\n" + text[m.end() :], encoding="utf-8")
    findings = check_settings(bundle, brief)
    assert findings, "a deleted block must be reported"
    assert {(f.agent, f.reason, f.found) for f in findings} == {("writer", "mismatch", "absent")}


def test_c3_3_a_line_naming_no_agent_fails_and_lists_references(tmp_path: Path) -> None:
    brief = CompanyBrief(**_brief_kwargs(adapter_preferences=["Illustration → codexlocal"]))
    findings = check_settings(_write(tmp_path, brief), brief)
    assert [(f.reason, f.severity) for f in findings] == [("no-agent", "fail")]
    assert "illustrator (Illustrator)" in findings[0].detail


def test_c3_3_unmatched_run_policy_reference_fails(tmp_path: Path) -> None:
    brief = CompanyBrief(**_brief_kwargs(run_policy_preferences=["ghost: max turns 5"]))
    findings = check_settings(_write(tmp_path, brief), brief)
    assert [(f.section, f.reason, f.severity) for f in findings] == [(12, "no-agent", "fail")]


def test_c3_4_a_note_warns_only(tmp_path: Path) -> None:
    note = "We hold a separate coding subscription; route opencode workers there later"
    brief = CompanyBrief(**_brief_kwargs(adapter_preferences=[note]))
    findings = check_settings(_write(tmp_path, brief), brief)
    assert [(f.line, f.reason, f.severity) for f in findings] == [(note, "note", "warn")]


def test_c3_5_no_stated_settings_no_findings(tmp_path: Path) -> None:
    brief = CompanyBrief(**_brief_kwargs())
    assert check_settings(_write(tmp_path, brief), brief) == []


def test_an_overridden_line_warns_and_the_governing_one_lands(tmp_path: Path) -> None:
    brief = CompanyBrief(
        **_brief_kwargs(adapter_preferences=["writer → stronger", "writer → balanced"])
    )
    findings = check_settings(_write(tmp_path, brief), brief)
    assert [(f.line, f.reason, f.severity) for f in findings] == [
        ("writer → stronger", "overridden", "warn")
    ]


def test_the_sanitised_fixture_reproduces_the_original_failure_shapes(tmp_path: Path) -> None:
    """SC-001 — every section 10/12 line of the fixture either lands or is reported."""
    brief = parse_brief(_FIXTURE_BRIEF.read_text(encoding="utf-8"))
    findings = check_settings(_write(tmp_path, brief), brief)
    got = sorted((f.line, f.reason) for f in findings)
    assert got == sorted(
        [
            ("Writing and editing → claudelocal on the stronger model", "no-agent"),
            ("Writing and editing → claudelocal on the stronger model", "no-agent"),
            ("Illustration → codexlocal", "no-agent"),
            (
                "We hold a separate coding subscription; route opencode workers there later",
                "note",
            ),
        ]
    )
    # ...and the lines that name agents properly all landed (no mismatch, no CEO false alarm).
    assert not any(f.reason == "mismatch" for f in findings)


def test_hermes_with_no_model_lands_and_a_stray_model_is_caught(tmp_path: Path) -> None:
    """ADR-047 amendment: hermes on its own default emits no model; one appearing is a miss."""
    brief = CompanyBrief(**_brief_kwargs(adapter_preferences=["Illustrator → hermeslocal"]))
    bundle = _write(tmp_path, brief)
    assert check_settings(bundle, brief) == []
    _edit_yaml(
        bundle,
        "illustrator",
        "type: hermes_local\n",
        f"type: hermes_local\n      config:\n        model: {AGENT_BALANCED_MODEL}\n",
    )
    findings = check_settings(bundle, brief)
    assert [(f.agent, f.reason, f.expected, f.found) for f in findings] == [
        ("illustrator", "mismatch", "absent", AGENT_BALANCED_MODEL)
    ]


def test_opencode_with_a_model_lands_and_a_changed_model_is_caught(tmp_path: Path) -> None:
    brief = CompanyBrief(
        **_brief_kwargs(adapter_preferences=["Illustrator → opencodelocal prov/model-a"])
    )
    bundle = _write(tmp_path, brief)
    assert check_settings(bundle, brief) == []
    _edit_yaml(bundle, "illustrator", "prov/model-a", "prov/model-b")
    findings = check_settings(bundle, brief)
    assert [(f.agent, f.reason) for f in findings] == [("illustrator", "mismatch")]


# --- section 7 stated days (feature 030, contract cadence-days C7) -----------

from paperclip_blueprints.models.cadence import Cadence  # noqa: E402

_NOTES = "The issue goes out on the 8th and the 22nd; a 3rd-party printer handles proofs."


def _routine_config(brief: CompanyBrief, cadence: Cadence) -> CompanyConfig:
    config = _crew_config(brief)
    task = config.tasks[0].model_copy(update={"recurrence": cadence})
    return config.model_copy(update={"tasks": [task]})


def _write_routine(tmp_path: Path, brief: CompanyBrief, cadence: Cadence) -> Path:
    return write_bundle(render_files(_routine_config(brief, cadence)), tmp_path / "bundle")


def test_c7_stated_days_a_routine_fires_on_yield_nothing(tmp_path: Path) -> None:
    brief = CompanyBrief(**_brief_kwargs(use_case_notes=_NOTES))
    bundle = _write_routine(tmp_path, brief, Cadence.of("biweekly", day_of_month=[8, 22]))
    assert check_settings(bundle, brief) == []


def test_c7_stated_days_no_routine_fires_on_warn_only(tmp_path: Path) -> None:
    """The reported failure: dates in section 7, a weekly routine in the bundle."""
    brief = CompanyBrief(**_brief_kwargs(use_case_notes=_NOTES))
    bundle = _write_routine(tmp_path, brief, Cadence.of("weekly"))
    findings = check_settings(bundle, brief)
    assert [(f.section, f.reason, f.severity) for f in findings] == [
        (7, "cadence-day", "warn"),
        (7, "cadence-day", "warn"),
    ]
    assert "8th" in findings[0].detail and "22nd" in findings[1].detail


def test_c7_ordinals_not_introduced_by_the_are_not_stated_days(tmp_path: Path) -> None:
    brief = CompanyBrief(**_brief_kwargs(use_case_notes="A 3rd-party printer; our 2nd editor."))
    bundle = _write_routine(tmp_path, brief, Cadence.of("weekly"))
    assert check_settings(bundle, brief) == []


def test_c7_a_daily_routine_fires_on_every_stated_day(tmp_path: Path) -> None:
    brief = CompanyBrief(**_brief_kwargs(use_case_notes=_NOTES))
    bundle = _write_routine(tmp_path, brief, Cadence.of("daily"))
    assert check_settings(bundle, brief) == []
