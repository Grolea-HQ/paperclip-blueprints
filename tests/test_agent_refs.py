"""The one agent-reference resolver shared by sections 10 and 12 (feature 029, ADR-047).

Contract clauses from ``specs/029-stated-settings-land/contracts/agent-references.md``.
"""

from dataclasses import dataclass

from paperclip_blueprints.renderers.agent_refs import resolve_reference


@dataclass
class _Ag:
    slug: str
    title: str
    name: str
    role: str | None = None


_CEO = _Ag("managing-editor", "Managing Editor", "Managing Editor", role="ceo")


def test_c1_1_role_names_the_root_whatever_its_slug_and_title() -> None:
    r = resolve_reference("CEO", [_CEO, _Ag("writer", "Writer", "Writer")])
    assert r.matched == ("managing-editor",)
    assert r.ok


def test_c1_2_a_unique_containing_agent_is_named() -> None:
    r = resolve_reference("writer", [_CEO, _Ag("staff-writer", "Staff Writer", "Staff Writer")])
    assert r.matched == ("staff-writer",)


def test_c1_3_several_containing_agents_are_ambiguous_and_match_nothing() -> None:
    agents = [_CEO, _Ag("copy-editor", "Copy Editor", "Copy Editor")]
    r = resolve_reference("editor", agents)
    assert r.matched == ()
    assert r.ambiguous == (("editor", ("managing-editor", "copy-editor")),)
    assert not r.ok


def test_c1_4_no_gerund_or_stem_matching() -> None:
    agents = [_Ag("writer", "Writer", "Writer"), _Ag("editor", "Editor", "Editor")]
    assert resolve_reference("writing", agents).matched == ()
    r = resolve_reference("Writing and editing", agents, split=True)
    assert r.matched == ()
    assert r.unmatched == ("Writing", "editing")


def test_c1_5_explicit_group_names_every_containing_agent() -> None:
    agents = [
        _Ag("backend-engineer", "Backend Engineer", "Backend Engineer"),
        _Ag("qa-engineer", "QA Engineer", "QA Engineer"),
        _Ag("writer", "Writer", "Writer"),
    ]
    r = resolve_reference("All engineers", agents)
    assert r.matched == ("backend-engineer", "qa-engineer")
    assert resolve_reference("every engineer", agents).matched == r.matched


def test_c1_5_bare_plural_is_not_a_group() -> None:
    agents = [_Ag("backend-engineer", "Backend Engineer", "B")]
    assert resolve_reference("engineers", agents).matched == ()


def test_c1_6_most_specific_exact_reference_wins() -> None:
    agents = [_Ag("analyst", "Analyst", "Analyst"), _Ag("senior-analyst", "Senior Analyst", "SA")]
    assert resolve_reference("senior-analyst", agents).matched == ("senior-analyst",)


def test_c1_7_an_agent_without_a_role_is_never_matched_by_a_role_word() -> None:
    agents = [_Ag("lead", "Lead", "Lead")]
    assert resolve_reference("CEO", agents).matched == ()


def test_exact_match_beats_containment() -> None:
    # "editor" names the agent called exactly that, not the CEO who merely contains it.
    agents = [_CEO, _Ag("editor", "Editor", "Editor")]
    assert resolve_reference("editor", agents).matched == ("editor",)


def test_split_lists_resolve_each_part() -> None:
    agents = [_Ag("writer", "Writer", "Writer"), _Ag("editor", "Editor", "Editor"), _CEO]
    r = resolve_reference("Writer, editor", agents, split=True)
    assert r.matched == ("writer", "editor")
    assert r.ok


def test_a_title_containing_and_is_not_split() -> None:
    agents = [_Ag("rd-lead", "Research and Development Lead", "R&D Lead")]
    r = resolve_reference("Research and Development Lead", agents, split=True)
    assert r.matched == ("rd-lead",)


def test_unsplit_reference_keeps_and_inside() -> None:
    agents = [_Ag("writer", "Writer", "Writer"), _Ag("editor", "Editor", "Editor")]
    # Whole text names both agents exactly (R2) — no split needed.
    assert resolve_reference("writer and editor", agents).matched == ("writer", "editor")


# --- exact matches are the guardrail for planner bindings (feature 031) -------


def test_exact_matches_are_marked() -> None:
    agents = [_CEO, _Ag("staff-writer", "Staff Writer", "Staff Writer")]
    assert resolve_reference("CEO", agents).exact == ("managing-editor",)
    assert resolve_reference("writer", agents).exact == ()  # R3 containment is not exact
    group = resolve_reference("All writers", agents)
    assert group.exact == ("staff-writer",)  # an explicit group is exact


def test_split_parts_keep_their_exact_matches() -> None:
    agents = [_CEO, _Ag("staff-writer", "Staff Writer", "Staff Writer")]
    r = resolve_reference("CEO, writer", agents, split=True)
    assert r.matched == ("managing-editor", "staff-writer")
    assert r.exact == ("managing-editor",)
