"""YAML frontmatter rendering for agentcompanies/v1 and paperclip/v1.

Uses ruamel.yaml (ADR-001, research R7): inline (flow) sequences for slug/tag lists, block
sequences for prose lists, ``null`` for None, and insertion-ordered keys.

Quoting follows what Paperclip's import reader accepts (ADR-053), which is a subset of YAML:
a quoted scalar is double-quoted, and every item of an inline sequence is double-quoted, so
both are JSON as well as YAML. A single-quoted scalar is valid YAML that the importer reads
with its quotes on, and an inline sequence of bare items is read as one string.
"""

from __future__ import annotations

import io
import json
import re
from collections.abc import Mapping
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString as DQ

# Characters that force quoting to keep YAML unambiguous. A bare ``/`` is valid in a YAML
# plain scalar (e.g. ``schema: agentcompanies/v1``), so it is deliberately NOT a trigger.
_NEEDS_QUOTE = set(" :#,[]{}\"'@`&*!|>%?")
_PLAIN = YAML(typ="safe")


def _needs_quote(value: str) -> bool:
    if value == "":
        return False
    if value != value.strip() or any(ch in _NEEDS_QUOTE for ch in value):
        return True
    if value.lower() in {"null", "true", "false", "yes", "no", "~"}:
        return True
    if not value[0].isalnum() or not value.isprintable():
        return True
    # Anything YAML would read as a number, date or other non-string ("12", "2026-01-01").
    try:
        return _PLAIN.load(value) != value
    except Exception:
        return True


# Characters JSON leaves raw that YAML does not accept raw, or treats as a line break.
_ESCAPE_MORE = re.compile("[\\x7f-\\x9f\\u2028\\u2029\\ufeff]")


def _quoted(value: str) -> str:
    """Render a string as one token that is both a JSON string and a YAML scalar."""
    text = json.dumps(value, ensure_ascii=False)
    return _ESCAPE_MORE.sub(lambda m: f"\\u{ord(m.group()):04x}", text)


class _Quoter:
    """Stands in for each quoted scalar while ruamel lays the document out.

    ruamel's own double-quoted style uses YAML escapes JSON does not have, and folds long
    scalars. So each quoted scalar is emitted as a short placeholder and replaced afterwards
    with the token from :func:`_quoted`.
    """

    def __init__(self, data: object) -> None:
        seen = json.dumps(data, default=str, ensure_ascii=False)
        self._mark = "bpq"
        while self._mark in seen:
            self._mark += "q"
        self._values: list[str] = []

    def hold(self, value: str) -> DQ:
        self._values.append(value)
        return DQ(f"{self._mark}{len(self._values) - 1}{self._mark}")

    def restore(self, text: str) -> str:
        pattern = re.compile(f'"{self._mark}(\\d+){self._mark}"')
        return pattern.sub(lambda m: _quoted(self._values[int(m.group(1))]), text)


def _convert(value: Any, key: str | None, flow_seq_keys: set[str], quoter: _Quoter) -> Any:
    if isinstance(value, Mapping):
        m = CommentedMap()
        for k, v in value.items():
            m[k] = _convert(v, k, flow_seq_keys, quoter)
        return m
    if isinstance(value, (list, tuple)):
        if key is not None and key in flow_seq_keys:
            # Inline: every string item quoted, so the line is a JSON array.
            seq = CommentedSeq(quoter.hold(i) if isinstance(i, str) else i for i in value)
            seq.fa.set_flow_style()
            return seq
        return CommentedSeq(_convert(item, None, flow_seq_keys, quoter) for item in value)
    if isinstance(value, str):
        return quoter.hold(value) if _needs_quote(value) else value
    return value


def dump_frontmatter(data: Mapping[str, Any], *, flow_seq_keys: set[str] | None = None) -> str:
    """Render ``data`` as a fenced YAML frontmatter block.

    Args:
        data: Insertion-ordered mapping of frontmatter keys to values.
        flow_seq_keys: Keys whose list values should render inline (``["a", "b"]``)
            instead of as block sequences.

    Returns:
        A string beginning and ending with a ``---`` fence line.
    """
    flow = flow_seq_keys or set()
    quoter = _Quoter(data)
    root = _convert(data, None, flow, quoter)

    yaml = YAML()
    yaml.default_flow_style = False
    yaml.allow_unicode = True
    yaml.width = 4096  # don't wrap long scalars
    # Block-sequence items indented 2 under their key.
    yaml.indent(mapping=2, sequence=4, offset=2)
    # Emit explicit ``null`` (not empty).
    yaml.representer.add_representer(
        type(None),
        lambda r, _d: r.represent_scalar("tag:yaml.org,2002:null", "null"),
    )

    buf = io.StringIO()
    yaml.dump(root, buf)
    body = quoter.restore(buf.getvalue()).rstrip("\n")
    return f"---\n{body}\n---\n"
