"""Tests for the skill's stage driver (``skill/paperclip-blueprint/scripts/bp.py``).

The driver's claim is that a bundle written stage by stage, with no model call, goes through
the same prompts, the same contract checks and the same render as ``blueprints generate``.
The parity tests therefore run the CLI pipeline and the driver over one set of answers and
compare what each sent and what each wrote; the rejection tests feed the driver an answer the
CLI pipeline is known to refuse.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from typer.testing import CliRunner

from paperclip_blueprints.cli import app
from paperclip_blueprints.generators.client import LLMClient
from paperclip_blueprints.models.input import parse_brief
from paperclip_blueprints.renderers.bundle import build_and_write, generate_bundle_full
from test_cli import (
    _AGENT,
    _GOAL_ASSIGN,
    _ORG_FULL,
    _dispatch,
    _dispatch_full,
)
from test_models import VALID_BRIEF

_BP_PATH = Path(__file__).resolve().parents[1] / "skill" / "paperclip-blueprint" / "scripts"


def _load_bp() -> ModuleType:
    spec = importlib.util.spec_from_file_location("bp", _BP_PATH / "bp.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["bp"] = module
    spec.loader.exec_module(module)
    return module


bp = _load_bp()

_CANON = (
    "**The release rubric.** Every candidate is scored on (1) *Crash budget* and "
    "(2) *Cold-start ceiling* before it may ship."
)


def _brief_text(*, canon: str | None = None) -> str:
    if canon is None:
        return VALID_BRIEF
    anchor = "Evenings only; optimize for async review."
    assert anchor in VALID_BRIEF
    return VALID_BRIEF.replace(anchor, f"{anchor}\n\n{canon}")


def _workspace(tmp_path: Path, *, single_agent: bool = False, canon: str | None = None) -> Any:
    brief = tmp_path / "brief.md"
    brief.write_text(_brief_text(canon=canon), encoding="utf-8")
    bp.init(brief, tmp_path / "work", single_agent=single_agent, force=False)
    return bp.Workspace.load(tmp_path / "work")


def _answer(ws: Any, job_id: str, text: str) -> tuple[int, dict[str, Any]]:
    path = ws.response_path(job_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return bp.accept(ws, job_id)


def _drive(ws: Any, transport: Any = _dispatch_full, *, until: str | None = None) -> list[Any]:
    """Answer every ready job from ``transport`` until none is ready (or ``until`` is next)."""
    requests = []
    while True:
        ready = bp.list_jobs(ws)["ready"]
        if not ready or (until is not None and until in ready):
            return requests
        for job_id in ready:
            request = bp.capture_request(ws, bp.find_job(ws, job_id))
            requests.append(request)
            code, document = _answer(ws, job_id, transport(system=request.system))
            assert code == bp.EXIT_OK, document


def _read_tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


# --- parity with the CLI pipeline --------------------------------------------------------


def test_the_driver_sends_exactly_the_requests_the_cli_pipeline_sends(tmp_path) -> None:
    sent: list[tuple[str, str]] = []

    def recording(**kwargs: Any) -> str:
        sent.append((str(kwargs["system"]), str(kwargs["user"])))
        return _dispatch_full(**kwargs)

    generate_bundle_full(parse_brief(VALID_BRIEF), LLMClient(_invoke=recording))

    requests = _drive(_workspace(tmp_path))

    assert sorted((r.system, r.user) for r in requests) == sorted(sent)
    assert len(sent) > 5  # the comparison is over a whole pipeline, not an empty pair


def test_the_driver_writes_the_bundle_the_cli_writes_byte_for_byte(tmp_path) -> None:
    cli_out = tmp_path / "cli"
    build_and_write(parse_brief(VALID_BRIEF), cli_out, LLMClient(_invoke=_dispatch_full))

    ws = _workspace(tmp_path)
    _drive(ws)
    code, document = bp.render(ws, tmp_path / "skill", force=False)

    assert code == bp.EXIT_OK, document
    assert _read_tree(tmp_path / "skill") == _read_tree(cli_out)


def test_single_agent_mode_writes_the_bundle_the_cli_writes(tmp_path) -> None:
    cli_out = tmp_path / "cli"
    build_and_write(
        parse_brief(VALID_BRIEF), cli_out, LLMClient(_invoke=_dispatch), single_agent=True
    )

    ws = _workspace(tmp_path, single_agent=True)
    _drive(ws, _dispatch)
    code, document = bp.render(ws, tmp_path / "skill", force=False)

    assert code == bp.EXIT_OK, document
    tree = _read_tree(tmp_path / "skill")
    assert tree == _read_tree(cli_out)
    assert len(tree) == 9


@pytest.mark.parametrize("command", ["validate", "inspect"])
def test_brief_commands_emit_the_cli_json_document(tmp_path, capsys, command) -> None:
    brief = tmp_path / "brief.md"
    brief.write_text(VALID_BRIEF, encoding="utf-8")
    expected = CliRunner().invoke(app, [command, "--input", str(brief), "--json"])

    code = bp.main([command, "--brief", str(brief), "--json"])

    assert code == expected.exit_code == 0
    assert capsys.readouterr().out == expected.stdout
    assert json.loads(expected.stdout)  # a document, not two empty strings agreeing


def test_validate_reports_a_structural_failure_as_the_cli_does(tmp_path, capsys) -> None:
    brief = tmp_path / "brief.md"
    brief.write_text(VALID_BRIEF.replace("## 3.", "## 33."), encoding="utf-8")
    expected = CliRunner().invoke(app, ["validate", "--input", str(brief), "--json"])

    code = bp.main(["validate", "--brief", str(brief), "--json"])

    assert code == expected.exit_code == 1
    assert capsys.readouterr().out == expected.stdout


def test_validate_human_output_matches_the_cli_on_success_and_on_failure(tmp_path, capsys) -> None:
    good = tmp_path / "good.md"
    good.write_text(VALID_BRIEF, encoding="utf-8")
    bad = tmp_path / "bad.md"
    bad.write_text(VALID_BRIEF.replace("## 3.", "## 33."), encoding="utf-8")

    for brief, exit_code in ((good, 0), (bad, 1)):
        expected = CliRunner().invoke(app, ["validate", "--input", str(brief)])
        code = bp.main(["validate", "--brief", str(brief)])
        captured = capsys.readouterr()

        assert code == expected.exit_code == exit_code
        assert captured.out + captured.err == expected.output
    assert "section 3" in expected.output  # the failing case said something specific


def test_check_canon_emits_the_cli_json_document(tmp_path, capsys) -> None:
    ws = _workspace(tmp_path, canon=_CANON)
    _drive(ws)
    out = tmp_path / "out"
    assert bp.render(ws, out, force=False)[0] == bp.EXIT_OK
    brief = str(tmp_path / "brief.md")
    expected = CliRunner().invoke(
        app, ["check-canon", "--input", brief, "--bundle", str(out), "--json"]
    )

    code = bp.main(["check-canon", "--brief", brief, "--bundle", str(out), "--json"])

    assert code == expected.exit_code == 0
    assert capsys.readouterr().out == expected.stdout
    assert json.loads(expected.stdout)["terms"]


def test_check_canon_refuses_an_empty_bundle_path(tmp_path, capsys) -> None:
    brief = tmp_path / "brief.md"
    brief.write_text(_brief_text(canon=_CANON), encoding="utf-8")

    with pytest.raises(SystemExit) as exit_info:
        bp.main(["check-canon", "--brief", str(brief), "--bundle", ""])

    assert exit_info.value.code == bp.EXIT_INPUT
    assert "empty" in capsys.readouterr().out


# --- the canon reaches each writer whole -------------------------------------------------


def test_the_operating_canon_is_in_every_procedure_prompt_verbatim(tmp_path) -> None:
    ws = _workspace(tmp_path, canon=_CANON)
    _drive(ws)
    prompts = {job.id: bp.render_prompt_text(ws, job) for job in bp.job_graph(ws)}

    carriers = [j for j in prompts if j.split(":")[0] in {"agent", "skill", "project", "task"}]
    assert len(carriers) >= 4
    for job_id in carriers:
        assert _CANON in prompts[job_id], job_id
    # Souls are excluded from canon by design (ADR-037); a prompt that carried it everywhere
    # would pass the loop above without the threading being selective at all.
    assert all(_CANON not in prompts[j] for j in prompts if j.startswith("soul:"))


def test_a_prompt_names_the_answer_file_and_carries_the_schema(tmp_path) -> None:
    ws = _workspace(tmp_path)
    text = bp.render_prompt_text(ws, bp.find_job(ws, "identity"))

    assert str(ws.response_path("identity")) in text
    assert '"north_star"' in text.split("## How to answer")[1]


# --- accept applies the generators' own checks -------------------------------------------


def _near_miss_agent() -> str:
    body = json.loads(_AGENT.strip().removeprefix("```json").removesuffix("```"))
    body["hands_to"] = [{"agent": "enginer", "flow": "release candidates"}]
    body["receives_from"] = []
    return json.dumps(body)


def test_a_handoff_to_an_agent_outside_the_plan_is_rejected_not_repaired(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, until="agent:ceo")

    code, document = _answer(ws, "agent:ceo", _near_miss_agent())

    assert code == bp.EXIT_REJECTED
    assert "enginer" in document["errors"][0]
    assert "Legal targets: engineer" in document["errors"][0]
    assert not ws.is_done("agent:ceo")
    # The rejection reaches the next writer through the prompt file itself.
    assert "enginer" in Path(document["prompt_file"]).read_text(encoding="utf-8")


def test_a_legal_handoff_is_accepted_and_reaches_the_rendered_file(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, until="agent:ceo")
    answer = _near_miss_agent().replace("enginer", "engineer")

    code, _ = _answer(ws, "agent:ceo", answer)
    _drive(ws)
    out = tmp_path / "out"
    bp.render(ws, out, force=False)

    assert code == bp.EXIT_OK
    assert "- engineer — release candidates" in (out / "agents/ceo/AGENTS.md").read_text()


def test_an_unsound_setting_binding_is_rejected(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, until="org")
    plan = json.loads(_ORG_FULL.strip().removeprefix("```json").removesuffix("```"))
    plan["setting_bindings"] = [{"line_id": "10.1", "agents": ["nobody"], "reason": ""}]

    code, document = _answer(ws, "org", json.dumps(plan))

    assert code == bp.EXIT_REJECTED
    assert "setting_bindings" in document["errors"][0]
    assert "nobody" in document["errors"][0]


def test_a_project_slug_is_normalised_and_its_tasks_follow(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, until="org")
    plan = _ORG_FULL.replace('"launch-v1"', '"first-launch"')
    assert "first-launch" in plan

    code, _ = _answer(ws, "org", plan)

    assert code == bp.EXIT_OK
    stored = ws.plan()
    assert [p.slug for p in stored.projects] == ["launch-v1"]  # slugify("Launch v1")
    assert [t.project for t in stored.tasks] == ["launch-v1"]


def test_goal_assignments_of_the_wrong_length_are_rejected(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, until="goals")

    code, document = _answer(ws, "goals", '{"assignments": [{"owner": "ceo", "level": "agent"}]}')

    assert code == bp.EXIT_REJECTED
    assert "expected exactly 2" in document["errors"][0]
    assert _answer(ws, "goals", _GOAL_ASSIGN)[0] == bp.EXIT_OK


def test_goal_assignment_to_an_unknown_owner_is_rejected(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, until="goals")
    answer = _GOAL_ASSIGN.replace('"engineer"', '"designer"')

    code, document = _answer(ws, "goals", answer)

    assert code == bp.EXIT_REJECTED
    assert "designer" in document["errors"][0]


def test_an_answer_that_is_not_json_is_rejected_with_the_parser_message(tmp_path) -> None:
    ws = _workspace(tmp_path)

    code, document = _answer(ws, "identity", "Here is the identity you asked for.")

    assert code == bp.EXIT_REJECTED
    assert "not valid JSON" in document["errors"][0]


# --- the retry bound ---------------------------------------------------------------------


def test_the_third_rejection_exhausts_the_job_until_it_is_reset(tmp_path) -> None:
    ws = _workspace(tmp_path)

    codes = [_answer(ws, "identity", "{}")[0] for _ in range(bp.MAX_ATTEMPTS)]

    assert codes == [bp.EXIT_REJECTED, bp.EXIT_REJECTED, bp.EXIT_EXHAUSTED]
    # A good answer is refused too: the bound is on the job, not on the answer's quality.
    good = _dispatch_full(system="identity")
    assert _answer(ws, "identity", good)[0] == bp.EXIT_EXHAUSTED
    assert bp.list_jobs(ws)["jobs"][0]["status"] == "exhausted"

    bp.reopen(ws, "identity", reason=None, reset=True)
    assert _answer(ws, "identity", good)[0] == bp.EXIT_OK


def test_a_job_cannot_be_accepted_before_what_it_depends_on(tmp_path) -> None:
    ws = _workspace(tmp_path)

    with pytest.raises(bp.DriverError, match="blocked on: identity"):
        _answer(ws, "org", _ORG_FULL)


def test_reaccepting_the_plan_drops_answers_written_against_the_old_one(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws)

    code, document = _answer(ws, "org", _ORG_FULL)

    assert code == bp.EXIT_OK
    assert "agent:ceo" in document["invalidated"]
    assert ws.is_done("identity") and not ws.is_done("agent:ceo")


def test_a_brief_edited_after_init_is_refused(tmp_path) -> None:
    ws = _workspace(tmp_path)
    (ws.root / "brief.md").write_text(VALID_BRIEF + "\n", encoding="utf-8")

    with pytest.raises(bp.DriverError, match="changed after `init`"):
        bp.Workspace.load(ws.root)


def test_init_refuses_an_invalid_brief_and_creates_nothing(tmp_path, capsys) -> None:
    brief = tmp_path / "brief.md"
    brief.write_text(VALID_BRIEF.replace("## 3.", "## 33."), encoding="utf-8")

    with pytest.raises(SystemExit) as exit_info:
        bp.main(["init", "--brief", str(brief), "--work", str(tmp_path / "work")])

    assert exit_info.value.code == bp.EXIT_INPUT
    assert "brief structure failed" in capsys.readouterr().out
    assert not (tmp_path / "work").exists()


# --- render ------------------------------------------------------------------------------


def _operations_missing_a_constraint(**kwargs: Any) -> str:
    """Canned answers whose operations manual drops one constraint from its anti-drift list."""
    text = _dispatch_full(**kwargs)
    if "operations" in str(kwargs["system"]).lower():
        assert '"No dark patterns."' in text
        return text.replace(', "No dark patterns."', "")
    return text


def test_a_rejected_bundle_is_dumped_aside_and_names_the_job_to_redo(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, _operations_missing_a_constraint)
    out = tmp_path / "out"

    code, document = bp.render(ws, out, force=False)

    assert code == bp.EXIT_REJECTED
    assert not out.exists()
    assert (tmp_path / "out-failed" / "VALIDATION-ERRORS.txt").is_file()
    assert any(v.startswith("S7:") for v in document["violations"])
    assert "operations" in document["redo"]

    reopened = bp.reopen(
        ws, "operations", reason="\n".join(document["redo"]["operations"]), reset=False
    )
    assert "S7:" in Path(reopened["prompt_file"]).read_text(encoding="utf-8")
    assert _answer(ws, "operations", _dispatch_full(system="operations"))[0] == bp.EXIT_OK
    assert bp.render(ws, out, force=False)[0] == bp.EXIT_OK
    assert (out / "OPERATIONS.md").is_file()


def test_the_third_rejected_render_leaves_no_attempt(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, _operations_missing_a_constraint)

    codes = [bp.render(ws, tmp_path / "out", force=False)[0] for _ in range(bp.MAX_ATTEMPTS + 1)]

    assert codes == [bp.EXIT_REJECTED, bp.EXIT_REJECTED, bp.EXIT_EXHAUSTED, bp.EXIT_EXHAUSTED]


def test_render_refuses_while_a_job_is_unaccepted(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, until="operations")

    with pytest.raises(bp.DriverError, match="operations"):
        bp.render(ws, tmp_path / "out", force=False)


def test_render_will_not_overwrite_a_non_empty_directory_without_force(tmp_path) -> None:
    ws = _workspace(tmp_path)
    _drive(ws)
    out = tmp_path / "out"
    out.mkdir()
    (out / "keep.txt").write_text("mine", encoding="utf-8")

    with pytest.raises(bp.DriverError, match="not empty"):
        bp.render(ws, out, force=False)
    assert (out / "keep.txt").read_text(encoding="utf-8") == "mine"

    assert bp.render(ws, out, force=True)[0] == bp.EXIT_OK
    assert (tmp_path / f"{out.name}.zip").is_file()
    assert not (out / "keep.txt").exists()


@pytest.mark.parametrize(
    ("violation", "expected"),
    [
        ("I16: agents/ceo/AGENTS.md asserts 'cron' but the bundle emits no routine", ["agent:ceo"]),
        ("S13: agents/engineer/SOUL.md references 'Company root'", ["soul:engineer"]),
        ("S6: agents/engineer/SOUL.md must include an idle-state belief", ["soul:engineer"]),
        ("I8: agent 'ceo' handoff names unknown agent 'cfo'", ["agent:ceo"]),
        ("I4: manager 'ceo' has 9 direct reports (limit 7)", ["org"]),
        ("S7: OPERATIONS.md anti-drift checks do not cover 'x'", ["operations"]),
        ("I11: per-agent budgets sum to 9 cents, exceeding the capital cap", []),
        ("I16: agents/ghost/AGENTS.md asserts 'cron' but the bundle emits no routine", []),
        # Template- or code-emitted text: the file's writer cannot clear it.
        ("S4: agents/ceo/AGENTS.md is missing section '## Mandate'", []),
        ("S2: agents/ceo/AGENTS.md must declare schema: agentcompanies/v1", []),
        ("I10: unexpected file agents/ceo/AGENTS.md", []),
        ("I12: project slug 'x' does not match its name", []),
        ("V-gov: agents/ceo/AGENTS.md is missing the idle-state protocol (ADR-022)", []),
        (
            "V-gov: CEO agents/ceo/AGENTS.md is missing section '## Company goals' "
            "(governance must reach the CEO via AGENTS.md, not OPERATIONS.md — ADR-022)",
            [],
        ),
        (
            "V-gov: CEO agents/ceo/AGENTS.md is missing section '## Critical rules' "
            "(governance must reach the CEO via AGENTS.md, not OPERATIONS.md — ADR-022)",
            ["operations"],
        ),
    ],
)
def test_a_violation_is_attributed_to_the_job_that_wrote_the_file(violation, expected) -> None:
    known = {"org", "operations", "agent:ceo", "soul:engineer"}

    assert bp.owning_jobs(violation, known) == expected


def test_a_schedule_claim_copied_from_operations_is_redone_once_not_per_agent() -> None:
    known = {"operations", "agent:ceo", "agent:engineer"}
    copied = [
        "I16: OPERATIONS.md asserts 'cron' but the bundle emits no routine",
        "I16: agents/ceo/AGENTS.md asserts 'cron' but the bundle emits no routine",
        "I16: agents/engineer/AGENTS.md asserts 'cron' but the bundle emits no routine",
    ]

    redo, unattributed = bp.attribute(copied, known)

    assert redo == {"operations": copied}
    assert unattributed == []
    # With no claim in OPERATIONS.md the claim is the agent's own text.
    assert bp.attribute(copied[1:2], known) == ({"agent:ceo": copied[1:2]}, [])


def test_preview_renders_the_accepted_identity_only(tmp_path, capsys) -> None:
    ws = _workspace(tmp_path)
    _drive(ws, until="org")

    assert bp.main(["preview", "--work", str(ws.root)]) == bp.EXIT_OK

    out = capsys.readouterr().out
    assert "schema: agentcompanies/v1" in out
    assert "$30,000 monthly net revenue within 12 months." in out


def test_a_relative_workspace_yields_absolute_prompt_and_answer_paths(
    tmp_path, capsys, monkeypatch
) -> None:
    (tmp_path / "brief.md").write_text(VALID_BRIEF, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert bp.main(["init", "--brief", "brief.md", "--work", "work"]) == bp.EXIT_OK
    capsys.readouterr()

    assert bp.main(["jobs", "--work", "work"]) == bp.EXIT_OK

    row = json.loads(capsys.readouterr().out)["jobs"][0]
    assert Path(row["prompt_file"]).is_absolute() and Path(row["response_file"]).is_absolute()
    assert row["response_file"] in Path(row["prompt_file"]).read_text(encoding="utf-8")
