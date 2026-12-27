"""End-to-end CLI tests for `generate --single-agent` (T043), mocked API.

A fake transport dispatches canned JSON by the system prompt so the whole real
pipeline runs without any live Anthropic call.
"""

import json
from pathlib import Path

from typer.testing import CliRunner

import paperclip_blueprints.cli as cli_module
from paperclip_blueprints.cli import app
from paperclip_blueprints.generators.client import LLMClient
from test_models import VALID_BRIEF


def _forbid_client():
    """A ``_make_client`` replacement that fails the test if ever called.

    Used to prove `validate` (and a pre-API `preview` abort) make zero API calls.
    """

    def _factory() -> LLMClient:
        raise AssertionError("no Anthropic client may be constructed here")

    return _factory


runner = CliRunner()

_IDENTITY = """```json
{"name": "Indie Game Studio", "description": "A solo-founder premium puzzle studio.",
 "goals": ["4.6+ rating sustained", "refund rate below 3% per quarter"],
 "we_are": "We are a single-title premium mobile studio.",
 "we_are_not": ["We are NOT a free-to-play studio.", "We are NOT a multi-title shop."],
 "north_star": "$30,000 monthly net revenue within 12 months.",
 "constraints": ["One title at a time.", "No dark patterns."],
 "tone": "purple", "mono": "N", "version": "1.0.0", "tags": []}
```"""

_ORG = """```json
{"agents": [{"slug": "ceo", "name": "CEO", "title": "CEO",
 "reports_to": null, "skills": ["release-checklist"]}], "projects": [], "tasks": []}
```"""

_SOUL = """```json
{"identity": "I am the CEO.", "what_we_are": "A single-title studio.",
 "product_reality": "One polished game.",
 "beliefs": ["Focus is the moat.", "Idle is a success state; I wait between cycles."],
 "how_i_act": ["I decide quickly on scope."], "what_i_dont_do": ["No dark patterns."],
 "my_north_star": "$30,000 MRR within 12 months."}
```"""

_AGENT = """```json
{"mandate": "Owns the north star and ships the title.",
 "triggers": ["A release candidate is ready."], "receives_from": [], "hands_to": [],
 "deliverables": ["Approved release builds."],
 "can_approve": ["Store metadata within the plan."],
 "must_escalate": ["Pricing changes."],
 "escalation_text": "Escalate to the operator on pricing.",
 "tools_role_specific": "Reviews build status in App Store Connect."}
```"""

_SKILL = """```json
{"slug": "release-checklist", "name": "release-checklist",
 "description": "Pre-submission checklist for a store release.",
 "when_to_load": ["A build is a release candidate."], "inputs": ["The candidate build."],
 "procedure": ["Verify the build number.", "Run the smoke pass."],
 "outputs": ["A signed-off build."], "anti_patterns": ["Shipping without the smoke pass."],
 "references": []}
```"""


def _dispatch(**kwargs: object) -> str:
    system = str(kwargs["system"]).lower()
    if "identity" in system:
        return _IDENTITY
    if "org" in system:
        return _ORG
    if "persona" in system:
        return _SOUL
    if "mandate" in system:
        return _AGENT
    if "skill" in system:
        return _SKILL
    raise AssertionError(f"unexpected system prompt: {system!r}")


# --- full multi-agent mocks -------------------------------------------------

_ORG_FULL = """```json
{"agents": [
  {"slug": "ceo", "name": "CEO", "title": "CEO",
   "reports_to": null, "skills": ["release-checklist"]},
  {"slug": "engineer", "name": "Engineer", "title": "Engineer",
   "reports_to": "ceo", "skills": ["release-checklist"]}
 ],
 "projects": [{"slug": "launch-v1", "name": "Launch v1", "owner": "engineer"}],
 "tasks": [{"slug": "ship-build", "name": "Ship the first build",
            "project": "launch-v1", "assignee": "engineer"}]}
```"""

_OPERATIONS = """```json
{"phase_model": "Build, then polish.",
 "idle_state_protocol": "Idle is a success state; wait between heartbeats.",
 "reporting_cadence": "Weekly to the CEO.", "comm_conventions": "Async first.",
 "approval_merge_rules": "The Board is the sole approver; agents escalate, not self-approve.",
 "delegation_checklist": ["Is the goal an outcome?"],
 "anti_drift_checks": ["We are NOT a free-to-play studio.", "We are NOT a multi-title shop.",
                       "One title at a time.", "No dark patterns."],
 "duplicate_prevention": "Check the inventory first.",
 "routine_slots": [],
 "critical_rules": ["Never ship without sign-off."]}
```"""

_PROJECT = """```json
{"summary": "Ship the first premium build to the store.",
 "success_condition": "A live, signed build that holds a 4.6+ rating."}
```"""

_TASK = """```json
{"objective": "Cut and upload the first release candidate.",
 "completion_criteria": ["Build uploads to the store", "Smoke pass is green"]}
```"""

# Goal-hierarchy owner assignment (ADR-025): one {owner, level} per company goal, in order.
# _IDENTITY carries two goals; assign one to the engineer and keep one cross-cutting.
_GOAL_ASSIGN = """```json
{"assignments": [{"owner": "engineer", "level": "agent"},
                 {"owner": "company", "level": "company"}]}
```"""


def _dispatch_full(**kwargs: object) -> str:
    system = str(kwargs["system"]).lower()
    if "identity" in system:
        return _IDENTITY
    if "org" in system:
        return _ORG_FULL
    if "persona" in system:
        return _SOUL
    if "mandate" in system:
        return _AGENT
    if "ownership" in system:  # goal-hierarchy owner assignment
        return _GOAL_ASSIGN
    if "operations" in system:
        return _OPERATIONS
    if "project" in system:
        return _PROJECT
    if "task" in system:
        return _TASK
    if "skill" in system:
        return _SKILL
    raise AssertionError(f"unexpected system prompt: {system!r}")


def _patch_client(monkeypatch, transport=_dispatch) -> None:
    monkeypatch.setattr(cli_module, "_make_client", lambda: LLMClient(_invoke=transport))


def _write_brief(tmp_path: Path, *, extra_canon: str | None = None) -> Path:
    """Write the shared fixture brief, optionally with marked-up operating canon.

    `extra_canon` is appended inside section 11, after its anchor — the only place canon
    can live and be read.
    """
    text = VALID_BRIEF
    if extra_canon is not None:
        text = text.replace(
            "Evenings only; optimize for async review.",
            "Evenings only; optimize for async review.\n\n" + extra_canon,
        )
    p = tmp_path / "brief.md"
    p.write_text(text, encoding="utf-8")
    return p


def test_generate_happy_path(tmp_path, monkeypatch) -> None:
    _patch_client(monkeypatch)
    brief = _write_brief(tmp_path)
    out = tmp_path / "out"
    result = runner.invoke(
        app, ["generate", "--input", str(brief), "--output", str(out), "--single-agent"]
    )
    assert result.exit_code == 0, result.output
    # --output IS the bundle root; no slug subdirectory is appended.
    dest = out
    assert not (out / "indie-game-studio").exists(), "must not nest a slug subdir under --output"
    files = {str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file()}
    assert len(files) == 9
    assert (tmp_path / "out.zip").is_file()
    assert (dest / "COMPANY.md").exists()
    assert (dest / "agents/ceo/SOUL.md").exists()


def test_generate_warns_but_succeeds_on_slug_divergence(tmp_path, monkeypatch) -> None:
    # A brief whose slug diverges from slugify(name) must still generate (divergence
    # can be intentional), while surfacing a non-blocking warning on stderr.
    _patch_client(monkeypatch)
    brief = tmp_path / "brief.md"
    brief.write_text(VALID_BRIEF.replace("**Slug:** indie-game-studio", "**Slug:** keying-test"))
    out = tmp_path / "out"
    result = runner.invoke(
        app, ["generate", "--input", str(brief), "--output", str(out), "--single-agent"]
    )
    assert result.exit_code == 0, result.output
    assert "warning:" in result.output
    assert "keying-test" in result.output
    assert (out / "COMPANY.md").exists()


def test_generate_default_is_full_multi_agent(tmp_path, monkeypatch) -> None:
    _patch_client(monkeypatch, _dispatch_full)
    brief = _write_brief(tmp_path)
    out = tmp_path / "out"
    result = runner.invoke(app, ["generate", "--input", str(brief), "--output", str(out)])
    assert result.exit_code == 0, result.output
    # Full bundle: multiple agents, the operations + inventory files, a project and a task.
    assert (out / "OPERATIONS.md").exists()
    assert (out / "PROJECT-INVENTORY.md").exists()
    assert (out / "agents/ceo/AGENTS.md").exists()
    assert (out / "agents/engineer/AGENTS.md").exists()
    assert (out / "projects/launch-v1/PROJECT.md").exists()
    assert (out / "tasks/ship-build/TASK.md").exists()
    # The README org chart wires the reporting edge.
    assert "ceo --> engineer" in (out / "README.md").read_text()


def _brief_with_settings(tmp_path: Path, adapter_line: str) -> Path:
    p = tmp_path / "brief.md"
    p.write_text(VALID_BRIEF.replace("- CEO → claudelocal opus", f"- {adapter_line}"))
    return p


def test_generate_exits_nonzero_when_a_stated_setting_did_not_land(tmp_path, monkeypatch) -> None:
    """Feature 029 C3.6 — loud: the bundle is written for inspection, and the run fails."""
    _patch_client(monkeypatch, _dispatch_full)
    brief = _brief_with_settings(tmp_path, "Engineering → codexlocal")
    out = tmp_path / "out"
    result = runner.invoke(app, ["generate", "--input", str(brief), "--output", str(out)])
    assert result.exit_code == 1, result.output
    assert (out / ".paperclip.yaml").exists()
    assert "settings: fail:" in result.output
    assert "'Engineering' names no agent" in result.output
    assert "1 stated setting(s) did not land" in result.output


def test_generate_succeeds_when_every_stated_setting_landed(tmp_path, monkeypatch) -> None:
    _patch_client(monkeypatch, _dispatch_full)
    brief = _brief_with_settings(tmp_path, "engineer → codexlocal")
    out = tmp_path / "out"
    result = runner.invoke(app, ["generate", "--input", str(brief), "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert "settings:" not in result.output
    assert "codex_local" in (out / ".paperclip.yaml").read_text()


def test_generate_note_line_warns_without_failing(tmp_path, monkeypatch) -> None:
    _patch_client(monkeypatch, _dispatch_full)
    brief = _brief_with_settings(tmp_path, "We may route some workers elsewhere later")
    out = tmp_path / "out"
    result = runner.invoke(app, ["generate", "--input", str(brief), "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert "settings: warn:" in result.output


def test_generate_prints_planner_bindings_and_lands_them(tmp_path, monkeypatch) -> None:
    """Feature 031 C4/C5 — a line no name can resolve lands through the planner's binding."""
    bound_org = _ORG_FULL.replace(
        "]}\n```",
        '], "setting_bindings": [{"line_id": "10.1", "agents": ["engineer"], "reason": ""}]}\n```',
    )
    assert "setting_bindings" in bound_org

    def dispatch(**kwargs: object) -> str:
        if "org" in str(kwargs["system"]).lower() and "identity" not in str(kwargs["system"]):
            return bound_org
        return _dispatch_full(**kwargs)

    _patch_client(monkeypatch, dispatch)
    brief = _brief_with_settings(tmp_path, "Shipping the build → codexlocal")
    out = tmp_path / "out"
    result = runner.invoke(app, ["generate", "--input", str(brief), "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert (
        "binding: 10.1 'Shipping the build → codexlocal' → engineer (bound by planner)"
        in result.output
    )
    assert "codex_local" in (out / ".paperclip.yaml").read_text()


_OPERATIONS_NO_ECHO = """```json
{"phase_model": "Build then polish.", "idle_state_protocol": "Idle is a success state.",
 "reporting_cadence": "Weekly.", "comm_conventions": "Async.",
 "approval_merge_rules": "The board approves strategy.", "delegation_checklist": ["outcome?"],
 "anti_drift_checks": ["Stay on mission and ship quality work."],
 "duplicate_prevention": "Check the inventory first.",
 "routine_slots": [], "critical_rules": ["Sign-off before ship."]}
```"""


def test_generate_dumps_failed_bundle_for_inspection(tmp_path, monkeypatch) -> None:
    # An OPERATIONS payload whose anti-drift checks echo none of the constraints
    # fails S7; the rejected bundle must be dumped to <output>-failed/ (#3).
    def failing_ops(**kwargs: object) -> str:
        if "operations" in str(kwargs["system"]).lower():
            return _OPERATIONS_NO_ECHO
        return _dispatch_full(**kwargs)

    _patch_client(monkeypatch, failing_ops)
    brief = _write_brief(tmp_path)
    out = tmp_path / "out"
    result = runner.invoke(app, ["generate", "--input", str(brief), "--output", str(out)])
    assert result.exit_code == 1
    assert not out.exists()  # no valid bundle written
    failed = tmp_path / "out-failed"
    assert failed.exists()
    assert (failed / "OPERATIONS.md").exists()  # the rejected artifact is inspectable
    errors = (failed / "VALIDATION-ERRORS.txt").read_text()
    assert "S7" in errors
    assert "REJECTED" in errors
    assert "-failed" in result.output


def test_generate_prints_cost_summary(tmp_path, monkeypatch) -> None:
    # A usage-reporting transport makes the run print its cost summary (SC-011).
    def with_usage(**kwargs: object) -> tuple[str, tuple[int, int]]:
        return (_dispatch_full(**kwargs), (5, 7))

    _patch_client(monkeypatch, with_usage)
    brief = _write_brief(tmp_path)
    out = tmp_path / "out"
    result = runner.invoke(app, ["generate", "--input", str(brief), "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert "cost:" in result.output
    assert "est. $" in result.output


def test_a_failed_run_still_prints_what_it_spent(tmp_path, monkeypatch) -> None:
    """A rejected bundle was still paid for; the operator needs that figure most then."""

    def failing_ops_with_usage(**kwargs: object) -> tuple[str, tuple[int, int]]:
        if "operations" in str(kwargs["system"]).lower():
            return (_OPERATIONS_NO_ECHO, (5, 7))
        return (_dispatch_full(**kwargs), (5, 7))

    _patch_client(monkeypatch, failing_ops_with_usage)
    brief = _write_brief(tmp_path)
    result = runner.invoke(
        app, ["generate", "--input", str(brief), "--output", str(tmp_path / "out")]
    )
    assert result.exit_code == 1
    assert "cost:" in result.output


def test_generate_invalid_brief_exits_nonzero(tmp_path, monkeypatch) -> None:
    _patch_client(monkeypatch)
    bad = tmp_path / "bad.md"
    bad.write_text("# Empty brief with no sections\n", encoding="utf-8")
    result = runner.invoke(
        app, ["generate", "--input", str(bad), "--output", str(tmp_path / "out"), "--single-agent"]
    )
    assert result.exit_code == 1
    # A document with no sections fails structurally, not on its fields: there is nothing
    # to read fields from, so reporting them would be reporting on the wrong text.
    assert "brief structure failed" in result.output
    assert "section 1 is missing" in result.output
    assert "not attempted" in result.output


# --- feature 017: an unknown timezone stops the run before it costs anything -


_BAD_TZ_BRIEF = VALID_BRIEF.replace(
    "- **Capital cap (EUR, one-time setup):** 400",
    "- **Capital cap (EUR, one-time setup):** 400\n- **Timezone (optional):** Europe/Helsinky",
)


def test_validate_rejects_an_unknown_timezone(tmp_path) -> None:
    # C2.2 / FR-008 — `validate` must refuse on the same terms as `generate`, so the error
    # surfaces at the cheapest point available to the operator.
    bad = tmp_path / "bad.md"
    bad.write_text(_BAD_TZ_BRIEF, encoding="utf-8")
    result = runner.invoke(app, ["validate", "--input", str(bad)])
    assert result.exit_code == 1
    assert "Europe/Helsinky" in result.output


def test_generate_with_unknown_timezone_makes_zero_api_calls(tmp_path, monkeypatch) -> None:
    """C2.1 / FR-007 / SC-005 — rejection is free, not merely early.

    Without this, FR-007 is satisfied by an ordering that nothing enforces: a correct
    implementation and one that happens to validate first look identical from the outside.
    Counting transport invocations is the mechanism check, not the instruction.
    """
    calls: list[str] = []

    def counting(**kwargs: object) -> str:
        calls.append(str(kwargs.get("system", "")))
        return _dispatch(**kwargs)

    _patch_client(monkeypatch, counting)
    bad = tmp_path / "bad.md"
    bad.write_text(_BAD_TZ_BRIEF, encoding="utf-8")
    out = tmp_path / "out"

    result = runner.invoke(
        app, ["generate", "--input", str(bad), "--output", str(out), "--single-agent"]
    )

    assert result.exit_code == 1
    assert "Europe/Helsinky" in result.output
    assert calls == [], "a brief rejected for a bad timezone must cost zero generation calls"
    assert not out.exists(), "a rejected brief must write no bundle"


def test_generate_malformed_response_leaves_no_partial_bundle(tmp_path, monkeypatch) -> None:
    def broken(**kwargs: object) -> str:
        system = str(kwargs["system"]).lower()
        if "identity" in system:
            return _IDENTITY
        return "no json here"  # org step fails

    _patch_client(monkeypatch, broken)
    brief = _write_brief(tmp_path)
    out = tmp_path / "out"
    result = runner.invoke(
        app, ["generate", "--input", str(brief), "--output", str(out), "--single-agent"]
    )
    assert result.exit_code == 1
    # A failed generation leaves no bundle at the output dir at all.
    assert not out.exists()


def test_generate_refuses_nonempty_dir_without_force(tmp_path, monkeypatch) -> None:
    _patch_client(monkeypatch)
    brief = _write_brief(tmp_path)
    out = tmp_path / "out"
    first = runner.invoke(
        app, ["generate", "--input", str(brief), "--output", str(out), "--single-agent"]
    )
    assert first.exit_code == 0
    second = runner.invoke(
        app, ["generate", "--input", str(brief), "--output", str(out), "--single-agent"]
    )
    assert second.exit_code == 1
    # with --force it succeeds
    forced = runner.invoke(
        app,
        ["generate", "--input", str(brief), "--output", str(out), "--single-agent", "--force"],
    )
    assert forced.exit_code == 0


def test_generate_writes_into_output_dir_no_slug_subdir(tmp_path, monkeypatch) -> None:
    """--output <dir> writes the bundle INTO <dir>, never <dir>/<slug>/."""
    _patch_client(monkeypatch)
    brief = _write_brief(tmp_path)
    out = tmp_path / "indie-game-studio"
    out.mkdir()  # operator points --output at a dir they already made
    result = runner.invoke(
        app, ["generate", "--input", str(brief), "--output", str(out), "--single-agent"]
    )
    assert result.exit_code == 0, result.output
    # COMPANY.md is a direct child of --output; the slug is NOT doubled.
    assert (out / "COMPANY.md").exists()
    assert not (out / "indie-game-studio").exists()
    assert str(out) in result.output  # reported destination is --output itself


# --- US2: validate (T044) ---------------------------------------------------


def test_validate_clean_brief_exits_zero(tmp_path, monkeypatch) -> None:
    # A clean brief validates with no API call (any client construction fails).
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path)
    result = runner.invoke(app, ["validate", "--input", str(brief)])
    assert result.exit_code == 0, result.output
    assert "indie-game-studio" in result.output


# --- US2: pattern validation + seeding (T038) -------------------------------


def test_validate_unknown_pattern_reports_available_set(tmp_path, monkeypatch) -> None:
    # An unknown use-case pattern is reported (FR-015) with zero API calls.
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    p = tmp_path / "brief.md"
    p.write_text(
        VALID_BRIEF.replace("**Your choice:** custom", "**Your choice:** franchise-empire"),
        encoding="utf-8",
    )
    result = runner.invoke(app, ["validate", "--input", str(p)])
    assert result.exit_code == 1
    assert "unknown use-case pattern" in result.output
    assert "solo-dev-shop" in result.output  # the available set is shown


def test_generate_passes_pattern_seed_into_org_planner(tmp_path, monkeypatch) -> None:
    captured: dict[str, str] = {}

    def capturing(**kwargs: object) -> str:
        if "org" in str(kwargs["system"]).lower():
            captured["org_user"] = str(kwargs["user"])
        return _dispatch_full(**kwargs)

    _patch_client(monkeypatch, capturing)
    p = tmp_path / "brief.md"
    p.write_text(
        VALID_BRIEF.replace("**Your choice:** custom", "**Your choice:** solo-dev-shop"),
        encoding="utf-8",
    )
    out = tmp_path / "out"
    result = runner.invoke(app, ["generate", "--input", str(p), "--output", str(out)])
    assert result.exit_code == 0, result.output
    # The solo-dev-shop seed reached the org planner prompt.
    assert "Suggested roles:" in captured["org_user"]
    assert "CTO" in captured["org_user"]


def test_validate_defective_brief_lists_all_violations(tmp_path, monkeypatch) -> None:
    # Two independent violations must BOTH be reported (FR-002 aggregation),
    # and still no API call is made.
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    bad = VALID_BRIEF.replace("**Slug:** indie-game-studio", "**Slug:** Indie Studio").replace(
        "2. **We are NOT** a multi-title shop. We do not split focus; "
        "the live title gets all attention.\n",
        "",
    )
    p = tmp_path / "bad.md"
    p.write_text(bad, encoding="utf-8")
    result = runner.invoke(app, ["validate", "--input", str(p)])
    assert result.exit_code == 1
    assert "slug" in result.output
    assert "we are not" in result.output.lower()


# --- US3: preview (T046) ----------------------------------------------------


def test_preview_prints_only_company_md_to_stdout(tmp_path, monkeypatch) -> None:
    _patch_client(monkeypatch)
    brief = _write_brief(tmp_path)
    result = runner.invoke(app, ["preview", "--input", str(brief)])
    assert result.exit_code == 0, result.output
    assert "schema: agentcompanies/v1" in result.output
    assert "# Indie Game Studio" in result.output
    # No bundle directory or sibling files are produced.
    assert not (tmp_path / "indie-game-studio").exists()


def test_preview_makes_exactly_one_identity_call(tmp_path, monkeypatch) -> None:
    calls: list[str] = []

    def counting(**kwargs: object) -> str:
        calls.append(str(kwargs["system"]).lower())
        return _dispatch(**kwargs)

    _patch_client(monkeypatch, counting)
    brief = _write_brief(tmp_path)
    result = runner.invoke(app, ["preview", "--input", str(brief)])
    assert result.exit_code == 0, result.output
    assert len(calls) == 1
    assert "identity" in calls[0]


def test_preview_output_flag_writes_only_company_md(tmp_path, monkeypatch) -> None:
    _patch_client(monkeypatch)
    brief = _write_brief(tmp_path)
    out = tmp_path / "preview" / "COMPANY.md"
    result = runner.invoke(app, ["preview", "--input", str(brief), "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert out.exists()
    assert "schema: agentcompanies/v1" in out.read_text(encoding="utf-8")
    # Only COMPANY.md lands in the output dir — no .paperclip.yaml/README/agent/skill.
    assert [p.name for p in out.parent.iterdir()] == ["COMPANY.md"]


def test_preview_invalid_brief_aborts_before_api(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    bad = tmp_path / "bad.md"
    bad.write_text("# Empty brief with no sections\n", encoding="utf-8")
    result = runner.invoke(app, ["preview", "--input", str(bad)])
    assert result.exit_code == 1
    assert "brief structure failed" in result.output


# --- check-canon (feature 016 / ADR-037) ------------------------------------


def _brief_with_canon(tmp_path: Path) -> Path:
    """A valid brief whose section 11 carries canon unique to it."""
    canon = (
        "**The maintenance-priority rubric.** Scored on two dimensions.\n"
        "(1) *Access difficulty* — closeness to the target class.\n"
        "(2) *Certification window* — measured after the fact, or merely projected.\n"
    )
    text = VALID_BRIEF.replace("**Other context:**\n", "**Other context:**\n\n" + canon)
    assert "Access difficulty" in text, "fixture error: canon was not injected"
    p = tmp_path / "brief.md"
    p.write_text(text, encoding="utf-8")
    return p


def test_check_canon_reports_missing_terms_without_any_api_call(tmp_path, monkeypatch) -> None:
    """The calibration entry point must work with no key and no generation.

    Without this, calibrating the thresholds would mean regenerating the bundle — the
    paid run the split exists to avoid.
    """
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _brief_with_canon(tmp_path)
    bundle = tmp_path / "bundle"
    (bundle / "skills" / "s").mkdir(parents=True)
    (bundle / "skills" / "s" / "SKILL.md").write_text(
        "Scoring uses Access difficulty.", encoding="utf-8"
    )
    (bundle / "COMPANY.md").write_text("Company doc.", encoding="utf-8")

    result = runner.invoke(app, ["check-canon", "--input", str(brief), "--bundle", str(bundle)])
    assert result.exit_code == 0, result.output
    assert "Access difficulty" in result.output
    # Carried once → thin, naming the file; never carried → missing, naming the term.
    assert "only one file" in result.output
    assert "Certification window" in result.output
    assert "appears in no generated file" in result.output


def test_check_canon_says_so_when_section_11_carries_no_marked_canon(tmp_path, monkeypatch) -> None:
    """A zero-term run must announce itself rather than reading as "all clear".

    The standard fixture's section 11 is unmarked prose ("Evenings only; optimize for
    async review."). Extraction keys on markdown emphasis, so nothing is recognised — and
    printing nothing would be this feature's own defect wearing a new hat: a silent gap
    one layer up, where the operator concludes the canon is carried when it was never
    even looked for.
    """
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "COMPANY.md").write_text("Unrelated content.", encoding="utf-8")

    result = runner.invoke(app, ["check-canon", "--input", str(brief), "--bundle", str(bundle)])
    assert result.exit_code == 0, result.output
    assert "extracted 0 canon term(s)" in result.output
    assert "no canon items were found" in result.output
    assert "markdown emphasis" in result.output


def test_check_canon_rejects_a_missing_bundle_directory(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _brief_with_canon(tmp_path)
    result = runner.invoke(
        app, ["check-canon", "--input", str(brief), "--bundle", str(tmp_path / "nope")]
    )
    assert result.exit_code == 1


def test_check_canon_refuses_an_empty_bundle_path(tmp_path, monkeypatch) -> None:
    """An empty --bundle must be fatal, never a silent fallback to the cwd.

    ``Path("")`` evaluates to ``PosixPath(".")`` and passes ``is_dir()``, so an unset shell
    variable would turn the scan into a confident report about the working directory —
    a check answering a different question than the one asked, which is the exact defect
    class this feature exists to close.
    """
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _brief_with_canon(tmp_path)
    result = runner.invoke(app, ["check-canon", "--input", str(brief), "--bundle", ""])
    assert result.exit_code == 1
    assert "empty" in result.output.lower()


def test_check_canon_refuses_a_directory_that_is_not_a_bundle(tmp_path, monkeypatch) -> None:
    """A non-empty path to the wrong tree fails the same way as an empty one."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _brief_with_canon(tmp_path)
    not_a_bundle = tmp_path / "src"
    not_a_bundle.mkdir()
    (not_a_bundle / "notes.md").write_text("unrelated", encoding="utf-8")
    result = runner.invoke(
        app, ["check-canon", "--input", str(brief), "--bundle", str(not_a_bundle)]
    )
    assert result.exit_code == 1
    assert "does not look like a rendered bundle" in result.output


# --- feature 020: machine-readable output ------------------------------------


def _json_out(result) -> dict:
    """Parse a command's stdout as one JSON document, proving nothing else is on it."""
    return json.loads(result.stdout)


def test_validate_json_emits_one_document_and_no_human_text(tmp_path, monkeypatch) -> None:
    """V1.2 — stdout carries the document and nothing else."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path)
    result = runner.invoke(app, ["validate", "--input", str(brief), "--json"])

    assert result.exit_code == 0, result.output
    document = _json_out(result)
    assert document["schema"] == "blueprints.validate/1"
    assert document["valid"] is True
    assert "brief OK" not in result.stdout


def test_validate_human_output_is_unchanged_without_the_flag(tmp_path, monkeypatch) -> None:
    """V1.1, FR-021 — the default is exactly what it was."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path)
    result = runner.invoke(app, ["validate", "--input", str(brief)])

    assert result.exit_code == 0
    assert result.stdout.startswith("brief OK: ")
    assert "{" not in result.stdout


def test_validate_json_and_human_modes_state_the_same_identity(tmp_path, monkeypatch) -> None:
    """V2.6, SC-012 — compared against each other, not asserted separately.

    Two tests each asserting a hardcoded name would both pass while disagreeing with the
    other; only comparing the modes catches a divergence.
    """
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path)

    human = runner.invoke(app, ["validate", "--input", str(brief)]).stdout.strip()
    document = _json_out(runner.invoke(app, ["validate", "--input", str(brief), "--json"]))

    assert human == f"brief OK: {document['brief']['name']} ({document['brief']['slug']})"


def test_validate_json_reports_a_structural_failure_by_class(tmp_path, monkeypatch) -> None:
    """V1.3, V2.2 — the class is read from the document; the status only says pass/fail."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    bad = tmp_path / "bad.md"
    bad.write_text("# no sections at all\n", encoding="utf-8")
    result = runner.invoke(app, ["validate", "--input", str(bad), "--json"])

    assert result.exit_code == 1
    document = _json_out(result)
    assert document["failureClass"] == "structural"
    assert document["fieldsChecked"] is False
    assert document["fieldMessages"] == []
    assert "brief" not in document


def test_check_canon_json_reports_findings_and_still_succeeds(tmp_path, monkeypatch) -> None:
    """K1.3, INV-002 — findings are advisory; only an operational failure fails the command."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(
        tmp_path,
        extra_canon="**The provenance citation format.** Every claim carries its source.",
    )
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "COMPANY.md").write_text("nothing relevant here\n", encoding="utf-8")

    result = runner.invoke(
        app, ["check-canon", "--input", str(brief), "--bundle", str(bundle), "--json"]
    )

    assert result.exit_code == 0, result.output
    document = _json_out(result)
    assert document["outcome"] == "scanned"
    assert document["counts"]["missing"] >= 1
    assert str(bundle) not in result.stdout


def test_check_canon_json_still_fails_on_an_operational_error(tmp_path, monkeypatch) -> None:
    """K1.4 — the existing guards keep their behaviour under --json."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path, extra_canon="**A rule.** Something.")
    result = runner.invoke(app, ["check-canon", "--input", str(brief), "--bundle", "", "--json"])
    assert result.exit_code == 1


def test_check_canon_human_output_is_unchanged_without_the_flag(tmp_path, monkeypatch) -> None:
    """K1.1, FR-021 — the default output keeps its shape."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(
        tmp_path,
        extra_canon="**The provenance citation format.** Every claim carries its source.",
    )
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "COMPANY.md").write_text("nothing relevant\n", encoding="utf-8")

    result = runner.invoke(app, ["check-canon", "--input", str(brief), "--bundle", str(bundle)])

    assert result.exit_code == 0, result.output
    assert "scanned 1 files in" in result.stdout
    assert "canon term(s) unique to section 11" in result.stdout
    assert "carried," in result.stdout


# --- feature 021: the inspect command ----------------------------------------


def test_inspect_json_embeds_the_validate_document_verbatim(tmp_path, monkeypatch) -> None:
    """I2.2, SC-004 — compared against the live command, not a fixture of its old shape.

    Two tests each asserting a hardcoded shape would both pass while disagreeing; only
    comparing the two commands catches a divergence.
    """
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path)

    inspected = json.loads(runner.invoke(app, ["inspect", "--input", str(brief), "--json"]).stdout)
    validated = json.loads(runner.invoke(app, ["validate", "--input", str(brief), "--json"]).stdout)
    assert inspected["validation"] == validated


def test_inspect_json_spans_reproduce_from_the_file_bytes(tmp_path, monkeypatch) -> None:
    """The guarantee end to end: read the file as bytes, slice, decode.

    This is the consumer's own procedure, run against the command's real output rather than
    against the typed result it derives from.
    """
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path)
    raw = brief.read_bytes()

    document = json.loads(runner.invoke(app, ["inspect", "--input", str(brief), "--json"]).stdout)
    assert document["sections"]
    for section in document["sections"]:
        sliced = raw[section["span"]["start"] : section["span"]["end"]].decode("utf-8")
        assert sliced.strip() == sliced
        assert section["heading"] not in sliced.splitlines()[:1] or not sliced


def test_inspect_exit_status_follows_validity(tmp_path, monkeypatch) -> None:
    """I1.3 — the class is read from the embedded document, the status only says pass/fail."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    good = _write_brief(tmp_path)
    assert runner.invoke(app, ["inspect", "--input", str(good), "--json"]).exit_code == 0

    bad = tmp_path / "bad.md"
    bad.write_text("# no sections\n", encoding="utf-8")
    result = runner.invoke(app, ["inspect", "--input", str(bad), "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["validation"]["failureClass"] == "structural"


def test_inspect_locates_sections_of_a_brief_that_does_not_parse(tmp_path, monkeypatch) -> None:
    """The moment locations are most useful."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    broken = tmp_path / "broken.md"
    broken.write_text(
        VALID_BRIEF.replace(
            "## 10. Adapter preferences (optional)",
            "## 10. Notes\n\nx\n\n## 11. Adapter preferences (optional)",
        ).replace("## 11. Anything else", "## 12. Anything else"),
        encoding="utf-8",
    )
    document = json.loads(runner.invoke(app, ["inspect", "--input", str(broken), "--json"]).stdout)
    assert document["validation"]["valid"] is False
    assert [s["ordinal"] for s in document["sections"]] == list(range(1, 13))
    assert document["brief"] is None


def test_inspect_human_mode_lists_sections_with_byte_ranges(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path)
    result = runner.invoke(app, ["inspect", "--input", str(brief)])
    assert result.exit_code == 0
    assert "brief valid" in result.stdout
    assert "1. Company name and slug" in result.stdout
    assert "{" not in result.stdout


def test_validate_and_check_canon_are_untouched_by_the_new_command(tmp_path, monkeypatch) -> None:
    """I6.1, INV-002 — adding a command must not move the shipped ones."""
    monkeypatch.setattr(cli_module, "_make_client", _forbid_client())
    brief = _write_brief(tmp_path)
    human = runner.invoke(app, ["validate", "--input", str(brief)])
    assert human.exit_code == 0
    assert human.stdout.strip() == "brief OK: Indie Game Studio (indie-game-studio)"
