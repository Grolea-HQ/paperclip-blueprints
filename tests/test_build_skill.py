"""Tests for the skill packaging script (``scripts/build_skill.py``).

A packaged skill has to run with nothing from this repository on its path, so the checks here
are about what the built folder contains and which copy of the package it imports — not about
whether the build command exits zero.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

_REPO = Path(__file__).resolve().parents[1]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_skill", _REPO / "scripts/build_skill.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_skill"] = module
    spec.loader.exec_module(module)
    return module


build_skill = _load()


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> tuple[Path, Path]:
    return build_skill.build(tmp_path_factory.mktemp("dist"))


def test_the_package_is_vendored_whole_except_the_cli(built) -> None:
    folder, _ = built
    vendored = folder / "scripts" / "paperclip_blueprints"
    source = _REPO / "src" / "paperclip_blueprints"

    def tree(root: Path) -> dict[str, bytes]:
        return {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        }

    expected = tree(source)
    assert expected.pop("cli.py")
    assert tree(vendored) == expected
    assert "generators/client.py" in expected and "templates/paperclip_yaml.j2" in expected


def test_brief_template_and_examples_are_copied_not_restated(built) -> None:
    folder, _ = built
    for source, name in build_skill.REFERENCE_COPIES.items():
        assert (folder / "references" / name).read_bytes() == (_REPO / source).read_bytes()
    assert len(build_skill.REFERENCE_COPIES) == 3


def test_the_built_driver_imports_the_vendored_package_not_the_installed_one(built) -> None:
    folder, _ = built
    scripts = folder / "scripts"
    probe = (
        "import sys; sys.argv = ['bp.py']; "
        f"sys.path.insert(0, {str(scripts)!r}); "
        "import bp, paperclip_blueprints; print(paperclip_blueprints.__file__)"
    )

    result = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True, cwd=folder
    )

    assert Path(result.stdout.strip()).is_relative_to(scripts)


def test_the_built_driver_validates_a_bundled_example_brief(built) -> None:
    folder, _ = built
    brief = folder / "references" / "example-brief-research-digest.md"

    result = subprocess.run(
        [sys.executable, str(folder / "scripts" / "bp.py"), "validate", "--brief", str(brief)],
        capture_output=True,
        text=True,
        cwd=folder,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("brief OK:")


def test_the_zip_holds_the_skill_folder_at_its_root(built) -> None:
    folder, archive = built
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()

    assert names and all(n.startswith("paperclip-blueprint/") for n in names)
    assert "paperclip-blueprint/SKILL.md" in names
    assert not any("__pycache__" in n or n.startswith("paperclip-blueprint/evals/") for n in names)
    # Running the built driver in the tests above leaves bytecode behind; the build does not.
    on_disk = {
        p.relative_to(folder.parent).as_posix()
        for p in folder.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    assert set(names) == on_disk


def test_the_zip_is_a_function_of_its_contents(tmp_path) -> None:
    first = build_skill.build(tmp_path / "a")[1].read_bytes()
    second = build_skill.build(tmp_path / "b")[1].read_bytes()

    assert first == second


def test_every_file_the_runbook_names_is_in_the_package(built) -> None:
    folder, _ = built

    assert build_skill.reference_problems(folder) == []

    (folder / "references" / "cli-parity.md").rename(folder / "references" / "moved.md")
    try:
        assert build_skill.reference_problems(folder) == [
            "SKILL.md names references/cli-parity.md, which is not in the package"
        ]
    finally:
        (folder / "references" / "moved.md").rename(folder / "references" / "cli-parity.md")


_GOOD = (
    "---\nname: paperclip-blueprint\ndescription: Generates bundles. Use when asked.\n---\nBody\n"
)


def test_the_shipped_skill_md_passes_the_upload_rules() -> None:
    text = (build_skill.SKILL_SRC / "SKILL.md").read_text(encoding="utf-8")

    assert build_skill.frontmatter_problems(text, folder="paperclip-blueprint") == []
    assert build_skill.frontmatter_problems(_GOOD, folder="paperclip-blueprint") == []


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        (("name: paperclip-blueprint", "name: Paperclip_Blueprint"), "lowercase"),
        (("name: paperclip-blueprint", "name: claude-blueprint"), "reserved word"),
        (("name: paperclip-blueprint", "name: other-skill"), "must equal the folder name"),
        (("description: Generates", "context: fork\ndescription: Generates"), "'context'"),
        (("Generates bundles.", "Generates <bundles>."), "angle brackets"),
        (("Generates bundles.", "x" * 1100), "1-1024 characters"),
        (("Body\n", "line\n" * 501), "under 500 lines"),
    ],
)
def test_a_skill_md_that_would_fail_upload_fails_the_build(mutation, expected) -> None:
    old, new = mutation
    assert old in _GOOD

    problems = build_skill.frontmatter_problems(
        _GOOD.replace(old, new), folder="paperclip-blueprint"
    )

    assert any(expected in p for p in problems), problems
