"""Tests for ``scripts/compare_bundles.py``: each figure must move when its subject does."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from paperclip_blueprints.generators.client import LLMClient
from paperclip_blueprints.models.input import parse_brief
from paperclip_blueprints.renderers.bundle import build_and_write
from test_cli import _dispatch_full
from test_models import VALID_BRIEF

_CANON = "**The release rubric.** Score each candidate on (1) *Crash budget* before it ships."


def _load() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "scripts" / "compare_bundles.py"
    spec = importlib.util.spec_from_file_location("compare_bundles", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["compare_bundles"] = module
    spec.loader.exec_module(module)
    return module


compare = _load()


@pytest.fixture
def pair(tmp_path) -> tuple[Path, Path]:
    """Two identical written bundles."""
    sides = tmp_path / "a", tmp_path / "b"
    for side in sides:
        build_and_write(parse_brief(VALID_BRIEF), side, LLMClient(_invoke=_dispatch_full))
    return sides


def _row(text: str, name: str) -> list[str]:
    line = next(ln for ln in text.splitlines() if ln.startswith(f"| {name} |"))
    return [cell.strip() for cell in line.strip("|").split("|")][1:]


def test_identical_bundles_report_no_difference(pair) -> None:
    text = compare.report(parse_brief(VALID_BRIEF), *pair)
    assert "- nothing differs" in text
    assert " only in " not in text
    left, right = _row(text, "files")
    assert left == right and int(left) > 5


def test_a_missing_skill_and_a_changed_budget_are_reported(pair) -> None:
    left, right = pair
    skill = sorted(p for p in (right / "skills").iterdir())[0]
    for path in skill.iterdir():
        path.unlink()
    skill.rmdir()
    config = right / ".paperclip.yaml"
    agent, before = next(iter(compare.agent_settings(compare.load(right)).items()))
    cents = round(float(before["budget"]) * 100)
    config.write_text(
        config.read_text().replace(f"budgetMonthlyCents: {cents}", "budgetMonthlyCents: 4200", 1)
    )
    text = compare.report(parse_brief(VALID_BRIEF), left, right)
    assert f"- skills only in cli: {skill.name}" in text
    was, now = _row(text, agent)
    assert before["budget"] in was and "42.00" in now


def test_canon_coverage_is_counted_per_side(pair) -> None:
    anchor = "Evenings only; optimize for async review."
    assert anchor in VALID_BRIEF
    brief = parse_brief(VALID_BRIEF.replace(anchor, f"{anchor}\n\n{_CANON}"))
    left, right = pair
    with (right / "OPERATIONS.md").open("a") as handle:
        handle.write("\nThe release rubric scores Crash budget.\n")
    missing = _row(compare.report(brief, left, right), "canon terms missing")
    assert int(missing[0]) > int(missing[1])


def test_single_company_files_compare_and_a_non_bundle_is_refused(pair, tmp_path, capsys) -> None:
    left, right = pair
    text = compare.report(parse_brief(VALID_BRIEF), left / "COMPANY.md", right / "COMPANY.md")
    assert _row(text, "files") == ["1", "1"]
    brief = tmp_path / "brief.md"
    brief.write_text(VALID_BRIEF)
    (tmp_path / "empty").mkdir()
    args = ["--brief", str(brief), "--left", str(left), "--right", str(tmp_path / "empty")]
    assert compare.main(args) == 1
    assert "no COMPANY.md" in capsys.readouterr().err


def test_list_items_are_counted_under_the_block_that_holds_them() -> None:
    text = "## Identity\n\n**We are not.**\n\n- a\n- b\n\n**Constraints.**\n\n- c\n"
    assert compare.section_bullets(text) == {"Identity": 0, "We are not": 2, "Constraints": 1}
