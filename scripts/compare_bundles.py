"""Compare two bundles generated from one brief, e.g. the CLI's and the skill's.

Two runs never write the same prose, so this reports what is comparable without judging it:
which files and entities each bundle has, how the code-owned settings came out, how much text
each kind of file holds, and how the brief's operating canon and stated settings landed. Every
figure is computed from the written files, by the same function for both sides. Quality is a
reading task; the report ends with the file pairs to read.

    uv run python scripts/compare_bundles.py --brief B.md --left cli-out --right skill-out

Either side may also be a single COMPANY.md (from ``preview``), compared against another one.
Prints Markdown. Exit code 0 for any completed comparison, 1 for unusable input.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import median
from typing import Any

from ruamel.yaml import YAML

from paperclip_blueprints.api import check_canon
from paperclip_blueprints.models.input import BriefError, CompanyBrief, parse_brief
from paperclip_blueprints.renderers.platform_claims import prose_claim_advisories
from paperclip_blueprints.validators.settings_coverage import check_settings

_TEXT_SUFFIXES = frozenset({".md", ".yaml", ".txt"})
_ENTITY_DIRS = ("agents", "skills", "projects", "tasks")


class CompareError(Exception):
    """An input is not something that can be compared."""


def load(path: Path) -> dict[str, str]:
    """Read a bundle directory, or one COMPANY.md, as relative path -> text."""
    if path.is_file():
        return {"COMPANY.md": path.read_text(encoding="utf-8")}
    if not (path / "COMPANY.md").is_file():
        raise CompareError(f"{path} is neither a file nor a bundle (no COMPANY.md at its root)")
    return {
        p.relative_to(path).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(path.rglob("*"))
        if p.is_file() and (p.suffix in _TEXT_SUFFIXES)
    }


def entities(files: Mapping[str, str], kind: str) -> list[str]:
    """Slugs of one entity kind, from the directory names."""
    return sorted({rel.split("/")[1] for rel in files if rel.startswith(f"{kind}/")})


def file_kind(rel: str) -> str:
    """Group key for a file: its name, so every AGENTS.md is measured together."""
    return rel.rsplit("/", 1)[-1]


def words(text: str) -> int:
    """Whitespace-separated words, frontmatter included."""
    return len(text.split())


def section_bullets(company_md: str) -> dict[str, int]:
    """Top-level list items under each ``##`` heading or ``**Label.**`` block of a COMPANY.md."""
    counts: dict[str, int] = {}
    heading = None
    for line in company_md.splitlines():
        if match := re.match(r"##\s+(.+)|\*\*([^*]+)\.\*\*", line):
            heading = (match.group(1) or match.group(2)).strip()
            counts[heading] = 0
        elif heading is not None and re.match(r"(?:[-*]|\d+\.)\s", line):
            counts[heading] += 1
    return counts


def agent_settings(files: Mapping[str, str]) -> dict[str, dict[str, str]]:
    """Per agent, the settings code writes: model, monthly budget, turn cap."""
    raw = files.get(".paperclip.yaml")
    data: dict[str, Any] = (YAML(typ="safe").load(raw) if raw else None) or {}
    out: dict[str, dict[str, str]] = {}
    for slug, block in (data.get("agents") or {}).items():
        block = block or {}
        adapter = block.get("adapter") or {}
        cents = block.get("budgetMonthlyCents")
        out[str(slug)] = {
            "model": str((adapter.get("config") or {}).get("model", "—")),
            "budget": f"{cents / 100:.2f}" if cents is not None else "—",
            "turns": str((block.get("runPolicy") or {}).get("maxTurnsPerRun", "—")),
        }
    return out


def routine_count(files: Mapping[str, str]) -> int:
    """Routines declared in ``.paperclip.yaml``."""
    raw = files.get(".paperclip.yaml")
    data = (YAML(typ="safe").load(raw) if raw else None) or {}
    return len(data.get("routines") or {})


def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows] + [""]


def report(
    brief: CompanyBrief, left: Path, right: Path, labels: tuple[str, str] = ("cli", "skill")
) -> str:
    """The comparison as Markdown."""
    sides = (left, right)
    loaded = tuple(load(side) for side in sides)
    out = [f"# {brief.name}: {labels[0]} vs {labels[1]}", ""]

    rows: list[list[object]] = [["files", *(len(f) for f in loaded)]]
    rows += [[kind, *(len(entities(f, kind)) for f in loaded)] for kind in _ENTITY_DIRS]
    rows.append(["routines", *(routine_count(f) for f in loaded)])
    out += ["## Shape", "", *_table(["", *labels], rows)]

    for kind in _ENTITY_DIRS:
        a, b = (set(entities(f, kind)) for f in loaded)
        if a != b:
            out.append(f"- {kind} only in {labels[0]}: {', '.join(sorted(a - b)) or 'none'}")
            out.append(f"- {kind} only in {labels[1]}: {', '.join(sorted(b - a)) or 'none'}")
    if out[-1] != "":
        out.append("")

    bullets = tuple(section_bullets(f["COMPANY.md"]) for f in loaded)
    headings = list(dict.fromkeys([*bullets[0], *bullets[1]]))
    rows = [[h, *(b.get(h, "absent") for b in bullets)] for h in headings]
    out += ["## COMPANY.md list items per section", "", *_table(["section", *labels], rows)]

    kinds = sorted({file_kind(rel) for f in loaded for rel in f})
    rows = []
    for kind in kinds:
        cells: list[object] = [kind]
        for files in loaded:
            sizes = [words(t) for rel, t in files.items() if file_kind(rel) == kind]
            cells.append(f"{median(sizes):.0f} (x{len(sizes)})" if sizes else "—")
        rows.append(cells)
    out += ["## Median words per file", "", *_table(["file", *labels], rows)]

    settings = tuple(agent_settings(f) for f in loaded)
    if any(settings):
        rows = []
        for slug in list(dict.fromkeys([*settings[0], *settings[1]])):
            cells = [slug]
            cells += [" / ".join(s[slug].values()) if slug in s else "absent" for s in settings]
            rows.append(cells)
        out += ["## Agent settings (model / monthly budget / turn cap)", ""]
        out += _table(["agent", *labels], rows)

    checks: list[list[object]] = []
    if brief.free_text:
        reports = tuple(check_canon(brief, f) for f in loaded)
        for state in ("carried", "thin", "missing"):
            checks.append([f"canon terms {state}", *(getattr(r.counts, state) for r in reports)])
    if all(side.is_dir() for side in sides):
        # Without the plan's bindings, which a written bundle does not carry: both sides are
        # resolved by name alone, so a line bound to an agent by meaning can read as a finding.
        findings = tuple(check_settings(side, brief) for side in sides)
        checks.append(
            [
                "setting lines unmatched by name (advisory)",
                *(sum(x.severity == "fail" for x in f) for f in findings),
            ]
        )
    checks.append(["outdated platform claims", *(len(prose_claim_advisories(f)) for f in loaded)])
    out += ["## Checks", "", *_table(["check", *labels], checks)]

    shared = [rel for rel in loaded[0] if rel in loaded[1] and loaded[0][rel] != loaded[1][rel]]
    out += ["## Read side by side", "", *(f"- {rel}" for rel in shared or ["nothing differs"])]
    return "\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Print the comparison. Returns the exit code."""
    parser = argparse.ArgumentParser(description="Compare two bundles generated from one brief.")
    parser.add_argument("--brief", type=Path, required=True)
    parser.add_argument("--left", type=Path, required=True, help="Bundle dir or COMPANY.md")
    parser.add_argument("--right", type=Path, required=True, help="Bundle dir or COMPANY.md")
    parser.add_argument("--labels", nargs=2, default=["cli", "skill"], metavar=("LEFT", "RIGHT"))
    args = parser.parse_args(argv)
    try:
        brief = parse_brief(args.brief.read_text(encoding="utf-8"))
        text = report(brief, args.left, args.right, (args.labels[0], args.labels[1]))
    except (BriefError, CompareError, OSError) as exc:
        print(f"cannot compare: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
