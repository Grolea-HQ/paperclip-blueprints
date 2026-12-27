"""S17: a bundle reads the same through Paperclip's import reader as through YAML (ADR-053)."""

from __future__ import annotations

import io

import pytest
from ruamel.yaml import YAML

from paperclip_blueprints.models.output import CompanyConfig
from paperclip_blueprints.renderers.frontmatter import dump_frontmatter
from paperclip_blueprints.renderers.render import render_files
from paperclip_blueprints.validators import BundleValidationError, validate_bundle
from paperclip_blueprints.validators.import_reader import (
    check_import_reading,
    read_document,
    read_frontmatter,
)
from test_models import _full_config_kwargs

# Strings a brief can put in a name, title or description.
_AWKWARD = [
    "Staff Writer",
    'Acme\'s "quoted" name: with a colon',
    "back\\slash",
    "nb\u00a0sp, em\u2014dash, \u00e9, \U0001f600",
    "tab\there",
    "line\nbreak",
    "\u2028separator",
    "\x07bell",
    "next\u0085line",
    "\ufeffbom",
    "del\x7f",
    "null",
    "true",
    "Yes",
    "- dash",
    "trailing ",
    "#hash",
    "12",
    "1.5",
    "2026-01-01",
    "0x1F",
    "1.0.0",
    "3d-artist",
    "bpq0bpq",
    "x" * 5000 + " y",
]


def _full_config() -> CompanyConfig:
    return CompanyConfig(**_full_config_kwargs())


def _yaml(frontmatter: str) -> object:
    return YAML(typ="safe").load(io.StringIO(frontmatter.removeprefix("---\n").rsplit("---", 1)[0]))


# --- the reader itself: the importer's rules, including the ones that lose data ---


def test_single_quoted_scalar_keeps_its_quotes() -> None:
    assert read_document("name: 'Staff Writer'") == {"name": "'Staff Writer'"}


def test_inline_list_of_bare_items_is_one_string() -> None:
    assert read_document("skills: [a, b]") == {"skills": "[a, b]"}


def test_inline_list_of_quoted_items_is_a_list() -> None:
    assert read_document('skills: ["a", "b"]') == {"skills": ["a", "b"]}


def test_double_quoted_scalar_is_unquoted() -> None:
    assert read_document('name: "it\'s \\"x\\": y"') == {"name": 'it\'s "x": y'}


def test_unquoted_list_item_with_a_colon_becomes_a_mapping() -> None:
    assert read_document("goals:\n  - 'reach: far'") == {"goals": [{"'reach": "far'"}]}
    assert read_document('goals:\n  - "reach: far"') == {"goals": ["reach: far"]}


def test_scalars_and_nesting() -> None:
    text = (
        "a: null\nb: true\nc: 12\nd: -1.5\ne: []\n# note\n"
        "f:\n  g: x\n  h:\n    - k: v\n      m: 2\n"
    )
    assert read_document(text) == {
        "a": None,
        "b": True,
        "c": 12,
        "d": -1.5,
        "e": [],
        "f": {"g": "x", "h": [{"k": "v", "m": 2}]},
    }


def test_frontmatter_needs_both_fences() -> None:
    assert read_frontmatter("---\nslug: ceo\n---\n\nbody") == {"slug": "ceo"}
    assert read_frontmatter("---\nslug: ceo\n") == {}
    assert read_frontmatter("slug: ceo\n") == {}


# --- what this tool writes ---


@pytest.mark.parametrize("value", _AWKWARD)
def test_a_written_scalar_is_read_back_by_both_readers(value: str) -> None:
    data = {"name": value, "goals": [value, "plain"], "skills": [value, "a-b"]}
    out = dump_frontmatter(data, flow_seq_keys={"skills"})
    assert read_frontmatter(out + "\nbody\n") == data
    assert _yaml(out) == data


def test_rendered_bundle_reads_the_same_both_ways() -> None:
    files = render_files(_full_config())
    assert check_import_reading(files) == []
    validate_bundle(_full_config(), files)


def test_agents_arrive_with_their_skills_and_projects_with_their_lead() -> None:
    config = _full_config()
    files = render_files(config)
    for agent in config.agents:
        read = read_frontmatter(files[f"agents/{agent.slug}/AGENTS.md"])
        assert read["skills"] == agent.skills
        assert read["name"] == agent.name
        assert read["title"] == agent.title
    manifest = read_document(files[".paperclip.yaml"])
    assert manifest["sidebar"]["agents"] == [a.slug for a in config.agents]
    for project in config.projects:
        assert manifest["projects"][project.slug] == {"leadAgentSlug": project.owner}
        assert read_frontmatter(files[f"projects/{project.slug}/PROJECT.md"])["name"] == (
            project.name
        )


# --- the check can fail ---


def _old_style(files: dict[str, str], rel: str, new: str, old: str) -> dict[str, str]:
    assert new in files[rel]
    return {**files, rel: files[rel].replace(new, old)}


def test_a_single_quoted_name_is_a_violation() -> None:
    files = render_files(_full_config())
    broken = _old_style(
        files, "COMPANY.md", 'name: "Indie Game Studio"', "name: 'Indie Game Studio'"
    )
    found = check_import_reading(broken)
    assert len(found) == 1
    assert found[0].startswith("S17: COMPANY.md: name is written as")
    with pytest.raises(BundleValidationError, match="S17"):
        validate_bundle(_full_config(), broken)


def test_an_inline_list_of_bare_items_is_a_violation() -> None:
    files = render_files(_full_config())
    rel = "agents/ceo/AGENTS.md"
    line = next(x for x in files[rel].splitlines() if x.startswith("skills: "))
    bare = line.replace('"', "")
    assert bare != line
    found = check_import_reading(_old_style(files, rel, line, bare))
    assert [f.split(" is written")[0] for f in found] == [f"S17: {rel}: skills"]


def test_an_unread_sidebar_is_a_violation() -> None:
    files = render_files(_full_config())
    broken = _old_style(files, ".paperclip.yaml", 'agents: ["ceo", "cto"]', "agents: [ceo, cto]")
    assert any("sidebar.agents" in f for f in check_import_reading(broken))


def test_files_the_importer_does_not_parse_are_not_checked() -> None:
    assert check_import_reading({"README.md": "---\nname: 'x'\n---\n", "SOUL.md": "x"}) == []
