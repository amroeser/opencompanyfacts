"""Field projection for MCP tool results: keep only the parts of a result a client asks for (the `fields` argument).

A path is a dotted list of keys, e.g. `data.rows[].code`:

    name      a key of an object (any characters but . [ ]); on a list it applies to every element
    *         every key of an object (financial values keyed by year: `rows[].values.*.value`)
    []  [*]   every element of a list
    [3]       one element of a list (the list shape stays: a list with that element)

Several paths are merged into one result with the original nesting, so a projected result still fits the tool's
output schema (the envelope's fields are all optional). Paths that match nothing are reported, not fatal: a model that
guessed a key gets the rest of its answer and a note naming the miss. Pure; no dependency beyond the standard library
(the jmespath package is not a dependency of this project, and reshaping expressions would break the output schemas).
"""
from __future__ import annotations

import re
from typing import Any

MAX_PATHS = 50
MAX_PATH_LEN = 200
MAX_SEGMENTS = 16
ALWAYS = ("error", "error_code", "next_cursor", "tool_version", "as_of", "data_as_of", "formula_version")
_TOKEN = re.compile(r"\[(\*|\d*)\]|([^.\[\]]+)|(\.)")

Step = tuple[str, Any]   # ("key", name) | ("any", None) | ("each", None) | ("index", n)


class FieldsError(ValueError):
    pass


def parse(path: str) -> list[Step]:
    """One path into steps. Raises FieldsError with a message that names the path."""
    if not isinstance(path, str) or not path.strip():
        raise FieldsError("empty path in fields")
    p = path.strip()
    if len(p) > MAX_PATH_LEN:
        raise FieldsError(f"path longer than {MAX_PATH_LEN} characters: {p[:40]}...")
    steps: list[Step] = []
    pos, expect_name = 0, True
    while pos < len(p):
        m = _TOKEN.match(p, pos)
        if not m:
            raise FieldsError(f"cannot read path {p!r} at position {pos}")
        bracket, name, dot = m.groups()
        if dot:
            if expect_name:
                raise FieldsError(f"empty segment in path {p!r}")
            expect_name = True
        elif name is not None:
            if not expect_name:
                raise FieldsError(f"missing '.' before {name!r} in path {p!r}")
            steps.append(("any", None) if name == "*" else ("key", name))
            expect_name = False
        else:
            if expect_name and steps:
                raise FieldsError(f"'[' right after '.' in path {p!r}")
            steps.append(("each", None) if bracket in ("", "*") else ("index", int(bracket)))
            expect_name = False
        pos = m.end()
    if expect_name:
        raise FieldsError(f"path {p!r} ends with '.'")
    if len(steps) > MAX_SEGMENTS:
        raise FieldsError(f"path {p!r} has more than {MAX_SEGMENTS} segments")
    return steps


def parse_all(fields: list[str] | None) -> list[list[Step]]:
    if fields is None:
        return []
    if not isinstance(fields, list) or not all(isinstance(f, str) for f in fields):
        raise FieldsError("fields must be a list of path strings, e.g. [\"data.rows[].code\"]")
    if len(fields) > MAX_PATHS:
        raise FieldsError(f"at most {MAX_PATHS} paths in fields")
    return [parse(f) for f in fields]


_MISSING = object()


def _project(value: Any, paths: list[tuple[int, list[Step]]], hits: set[int]) -> Any:
    """value cut down to the given (path id, remaining steps); hits collects the ids of paths that reached a leaf."""
    whole = [i for i, s in paths if not s]
    if whole:
        hits.update(whole)
        return value
    if isinstance(value, dict):
        out: dict = {}
        for k, v in value.items():
            sub = [(i, s[1:]) for i, s in paths if s[0] == ("key", k) or s[0][0] == "any"]
            if sub:
                r = _project(v, sub, hits)
                if r is not _MISSING:
                    out[k] = r
        return out if out else _MISSING
    if isinstance(value, list):
        out_l = []
        for n, item in enumerate(value):
            sub = []
            for i, s in paths:
                kind = s[0][0]
                if kind == "each" or (kind == "index" and s[0][1] == n):
                    sub.append((i, s[1:]))
                elif kind in ("key", "any"):          # a key on a list applies to every element
                    sub.append((i, s))
            if sub:
                r = _project(item, sub, hits)
                if r is not _MISSING:
                    out_l.append(r)
        return out_l if out_l else _MISSING
    return _MISSING


def project(result: dict, fields: list[str], always: tuple[str, ...] = ALWAYS) -> tuple[dict, list[str]]:
    """(projected result, paths that matched nothing). Keys in `always` are kept whenever the result has them."""
    parsed = parse_all(fields)
    hits: set[int] = set()
    out = _project(result, list(enumerate(parsed)), hits)
    out = out if isinstance(out, dict) else {}
    for k in always:
        if k in result and k not in out:
            out[k] = result[k]
    return out, [f for i, f in enumerate(fields) if i not in hits]
