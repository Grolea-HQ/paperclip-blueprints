"""A bundle must read the same through Paperclip's import reader as through YAML (S17).

Paperclip's company import does not read frontmatter or ``.paperclip.yaml`` with a general
YAML parser. Its reader is line-based and accepts a subset: a scalar is a bare token, a
number, ``true``/``false``/``null``, or a JSON value when it starts with ``"``, ``[`` or
``{``. Valid YAML outside that subset is not rejected. It is read as something else: a
single-quoted scalar keeps its quotes, and a flow sequence of bare items (``[a, b]``) becomes
one string, which the importer then ignores where it expects a list.

So a bundle can be valid YAML, pass every shape check, and still import with quoted names and
no skill attached to any agent. This module models that reader (as released in Paperclip
v2026.1214.0, unchanged in v2026.1221.0) and compares it, value by value, with a YAML parser
over every file the importer parses. Any difference is a violation.

The model follows the importer's reading rules, not its code. When the importer changes its
reader, this module needs a reader of its own, in the sense of ADR-052: a person who reads
the new release.
"""

from __future__ import annotations

import io
import json
import re
from typing import Any

from ruamel.yaml import YAML

__all__ = [
    "check_import_reading",
    "read_document",
    "read_frontmatter",
]

_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_JSON_OPENERS = ('"', "[", "{")

# Files whose frontmatter the importer parses.
_FRONTMATTER_SUFFIXES = ("AGENTS.md", "SKILL.md", "PROJECT.md", "TASK.md")


def _reject_constant(token: str) -> Any:
    raise ValueError(f"not JSON: {token}")


def _scalar(raw: str) -> Any:
    token = raw.strip()
    if token == "":
        return ""
    if token in ("null", "~"):
        return None
    if token == "true":
        return True
    if token == "false":
        return False
    if token == "[]":
        return []
    if token == "{}":
        return {}
    if _NUMBER.fullmatch(token):
        return float(token) if "." in token else int(token)
    if token.startswith(_JSON_OPENERS):
        try:
            return json.loads(token, parse_constant=_reject_constant)
        except ValueError:
            return token
    return token


def _lines(raw: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for line in raw.split("\n"):
        content = line.strip()
        if content and not content.startswith("#"):
            out.append((len(line) - len(line.lstrip(" ")), content))
    return out


def _block(lines: list[tuple[int, str]], index: int, level: int) -> tuple[Any, int]:
    if index >= len(lines) or lines[index][0] < level:
        return {}, index

    if lines[index][0] == level and lines[index][1].startswith("-"):
        values: list[Any] = []
        while index < len(lines):
            indent, content = lines[index]
            if indent != level or not content.startswith("-"):
                break
            rest = content[1:].strip()
            index += 1
            if not rest:
                nested, index = _block(lines, index, level + 2)
                values.append(nested)
                continue
            sep = rest.find(":")
            if sep > 0 and not rest.startswith(_JSON_OPENERS):
                item: dict[str, Any] = {rest[:sep].strip(): _scalar(rest[sep + 1 :])}
                if index < len(lines) and lines[index][0] > level:
                    nested, index = _block(lines, index, level + 2)
                    if isinstance(nested, dict):
                        item.update(nested)
                values.append(item)
                continue
            values.append(_scalar(rest))
        return values, index

    record: dict[str, Any] = {}
    while index < len(lines):
        indent, content = lines[index]
        if indent < level:
            break
        sep = content.find(":")
        if indent != level or sep <= 0:
            index += 1
            continue
        key = content[:sep].strip()
        rest = content[sep + 1 :].strip()
        index += 1
        if not rest:
            record[key], index = _block(lines, index, level + 2)
            continue
        record[key] = _scalar(rest)
    return record, index


def read_document(raw: str) -> dict[str, Any]:
    """Read a YAML document the way Paperclip's import does."""
    lines = _lines(raw)
    if not lines:
        return {}
    value, _ = _block(lines, 0, lines[0][0])
    return value if isinstance(value, dict) else {}


def _frontmatter_text(markdown: str) -> str | None:
    text = markdown.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return None
    closing = text.find("\n---\n", 4)
    if closing < 0:
        return None
    return text[4:closing]


def read_frontmatter(markdown: str) -> dict[str, Any]:
    """Read a Markdown file's frontmatter the way Paperclip's import does."""
    raw = _frontmatter_text(markdown)
    return {} if raw is None else read_document(raw.strip())


def _differences(expected: Any, found: Any, path: str) -> list[str]:
    if isinstance(expected, dict) and isinstance(found, dict):
        out: list[str] = []
        for key in expected:
            where = f"{path}.{key}" if path else str(key)
            if key not in found:
                out.append(f"{where} is not read at all")
            else:
                out += _differences(expected[key], found[key], where)
        out += [f"{path}.{key} is read but not written" for key in found if key not in expected]
        return out
    if isinstance(expected, list) and isinstance(found, list) and len(expected) == len(found):
        out = []
        for i, (e, f) in enumerate(zip(expected, found, strict=True)):
            out += _differences(e, f, f"{path}[{i}]")
        return out
    if expected is None and found == {}:
        return []  # a key with no value: YAML says null, the importer an empty mapping
    if isinstance(expected, bool) or isinstance(found, bool):
        same = expected is found
    elif isinstance(expected, (int, float)) and isinstance(found, (int, float)):
        same = float(expected) == float(found)
    else:
        same = type(expected) is type(found) and expected == found
    if same:
        return []
    return [f"{path} is written as {_show(expected)} but Paperclip reads {_show(found)}"]


def _show(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= 80 else text[:77] + "..."


def _plain(value: Any) -> Any:
    """Reduce a parsed YAML tree to plain dicts, lists and scalars."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def check_import_reading(files: dict[str, str]) -> list[str]:
    """Return an S17 violation for each value Paperclip's import would read differently."""
    violations: list[str] = []
    for rel in sorted(files):
        if rel == ".paperclip.yaml":
            raw: str | None = files[rel]
        elif rel == "COMPANY.md" or rel.endswith(_FRONTMATTER_SUFFIXES):
            raw = _frontmatter_text(files[rel])
        else:
            continue
        if raw is None:
            continue
        try:
            expected = _plain(YAML(typ="safe").load(io.StringIO(raw)) or {})
        except Exception as exc:
            violations.append(f"S17: {rel} is not valid YAML: {exc}".splitlines()[0])
            continue
        found = read_document(raw.strip() if rel != ".paperclip.yaml" else raw)
        for difference in _differences(expected, found, ""):
            violations.append(f"S17: {rel}: {difference}")
    return violations
