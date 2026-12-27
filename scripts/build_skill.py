"""Package the standalone skill: a self-contained folder and a zip for upload.

The skill's source (``skill/paperclip-blueprint/``) holds only what is written for the skill:
the runbook, its references and the stage driver. Everything the driver shares with the CLI is
copied in here at build time, from the one place it is maintained:

- the ``paperclip_blueprints`` package, minus the CLI module, into ``scripts/``
- the brief template and the example briefs, from ``examples/``, into ``references/``

So a packaged skill cannot drift from the code it was built from, and nothing is copied by
hand. Standard library only; run it with ``uv run python scripts/build_skill.py``.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL_NAME = "paperclip-blueprint"
SKILL_SRC = REPO / "skill" / SKILL_NAME
PACKAGE_SRC = REPO / "src" / "paperclip_blueprints"

# The CLI is the one module the skill replaces rather than reuses; it is also the only one
# that imports the CLI framework, which the skill does not depend on.
PACKAGE_EXCLUDED = frozenset({"cli.py"})

# Copied from examples/ under the name the runbook refers to.
REFERENCE_COPIES = {
    "examples/input-template.md": "brief-template.md",
    "examples/example-brief-indie-game-studio.md": "example-brief-indie-game-studio.md",
    "examples/example-brief-research-digest.md": "example-brief-research-digest.md",
}

# Development-only content of the skill source that a packaged skill does not carry.
SKILL_EXCLUDED_DIRS = frozenset({"evals", "__pycache__"})

# Frontmatter keys every surface accepts. A key outside this set makes an upload fail.
ALLOWED_FRONTMATTER = frozenset(
    {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
)
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_COMPATIBILITY = 500
MAX_BODY_LINES = 500

# A fixed timestamp makes the zip a function of its contents alone.
_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


class BuildError(Exception):
    """The skill source cannot be packaged as it stands."""


def parse_frontmatter(skill_md: str) -> tuple[dict[str, str], str]:
    """Split a SKILL.md into its frontmatter keys and its body.

    Only single-line ``key: value`` pairs are read, which is all this skill uses; anything
    else in the block is reported rather than guessed at.
    """
    match = re.match(r"\A---\n(.*?)\n---\n(.*)\Z", skill_md, re.DOTALL)
    if match is None:
        raise BuildError("SKILL.md must start with a '---' frontmatter block")
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if not sep or not key.strip() or line[:1].isspace():
            raise BuildError(f"SKILL.md frontmatter line is not 'key: value': {line!r}")
        fields[key.strip()] = value.strip()
    return fields, match.group(2)


def frontmatter_problems(skill_md: str, *, folder: str) -> list[str]:
    """Return every way the SKILL.md breaks the rules shared by all install surfaces."""
    fields, body = parse_frontmatter(skill_md)
    problems = [
        f"frontmatter key {key!r} is not accepted on upload"
        for key in sorted(set(fields) - ALLOWED_FRONTMATTER)
    ]
    name = fields.get("name", "")
    if not NAME_RE.match(name) or len(name) > MAX_NAME:
        problems.append(f"name {name!r} must be lowercase letters, digits and single hyphens")
    if name != folder:
        problems.append(f"name {name!r} must equal the folder name {folder!r}")
    if any(word in name for word in ("claude", "anthropic")):
        problems.append(f"name {name!r} contains a reserved word")
    description = fields.get("description", "")
    if not description or len(description) > MAX_DESCRIPTION:
        problems.append(f"description must be 1-{MAX_DESCRIPTION} characters")
    if "<" in description or ">" in description:
        problems.append("description must not contain angle brackets")
    if len(fields.get("compatibility", "")) > MAX_COMPATIBILITY:
        problems.append(f"compatibility must be at most {MAX_COMPATIBILITY} characters")
    if len(body.splitlines()) > MAX_BODY_LINES:
        problems.append(f"SKILL.md body must stay under {MAX_BODY_LINES} lines")
    return problems


def reference_problems(skill_dir: Path) -> list[str]:
    """Every ``references/`` or ``scripts/`` path SKILL.md names must exist in the package."""
    text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    named = sorted(set(re.findall(r"`((?:references|scripts)/[A-Za-z0-9_./-]+)`", text)))
    return [
        f"SKILL.md names {rel}, which is not in the package"
        for rel in named
        if not (skill_dir / rel).is_file()
    ]


def _ignore_pycache(_directory: object, names: list[str]) -> list[str]:
    return [n for n in names if n == "__pycache__" or n.endswith((".pyc", ".pyo"))]


def build(out_dir: Path) -> tuple[Path, Path]:
    """Assemble the skill folder and its zip under ``out_dir``.

    Returns:
        The skill folder and the zip.

    Raises:
        BuildError: if the SKILL.md breaks a packaging rule or names a file that is absent.
    """
    problems = frontmatter_problems(
        (SKILL_SRC / "SKILL.md").read_text(encoding="utf-8"), folder=SKILL_NAME
    )
    if problems:
        raise BuildError("; ".join(problems))

    target = out_dir / SKILL_NAME
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(
        SKILL_SRC,
        target,
        ignore=lambda directory, names: [
            n for n in names if n in SKILL_EXCLUDED_DIRS or n in _ignore_pycache(directory, names)
        ],
    )

    package = target / "scripts" / PACKAGE_SRC.name
    shutil.copytree(PACKAGE_SRC, package, ignore=_ignore_pycache)
    for excluded in PACKAGE_EXCLUDED:
        (package / excluded).unlink()

    for source, name in REFERENCE_COPIES.items():
        shutil.copyfile(REPO / source, target / "references" / name)

    missing = reference_problems(target)
    if missing:
        raise BuildError("; ".join(missing))

    archive = out_dir / f"{SKILL_NAME}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(p for p in target.rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(path.relative_to(out_dir).as_posix(), date_time=_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if path.name == "bp.py" else 0o644) << 16
            bundle.writestr(info, path.read_bytes())
    (target / "scripts" / "bp.py").chmod(0o755)
    return target, archive


def main(argv: list[str] | None = None) -> int:
    """Build the skill. Returns the process exit code."""
    parser = argparse.ArgumentParser(description="Package the standalone skill.")
    parser.add_argument(
        "--out", type=Path, default=REPO / "dist", help="Output directory (default: dist/)."
    )
    args = parser.parse_args(argv)
    try:
        folder, archive = build(args.out)
    except BuildError as exc:
        print(f"build failed: {exc}", file=sys.stderr)
        return 1
    files = sum(1 for p in folder.rglob("*") if p.is_file())
    print(f"skill folder: {folder} ({files} files)")
    print(f"upload zip:   {archive} ({archive.stat().st_size // 1024} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
