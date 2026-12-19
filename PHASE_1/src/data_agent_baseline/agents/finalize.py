"""Conservative output normalization using the actual observed query and result."""
from __future__ import annotations

import re
from collections import Counter

SOURCE = re.compile(
    r'(?:(?:"[^"]+"|\w+)\.)?("[^"]+"|\w+)(?:\s+AS\s+("[^"]+"|\w+))?', re.I
)
KEEP_NAMES = re.compile(r"\b(alias|headers?|column names?|named as|label(?:led)? as|call it)\b", re.I)
KEEP_ORDER = re.compile(
    r"\b(order(?:ed)?|sort(?:ed)?|ascending|descending|rank(?:ed|ing)?|chronological|alphabetical(?:ly)?|lexicographic(?:ally)?|"
    r"sequence|first|last|top|bottom|original|preserve|before|after)\b", re.I
)


def direct_fields(sql, columns):
    """Recognize a small safe projection subset. Decline ambiguous computed projections."""
    match = re.match(r"\s*SELECT\s+(?:DISTINCT\s+)?(.+?)\s+FROM\s+", sql, re.I | re.S)
    if not match or re.search(r"\b(UNION|EXCEPT|INTERSECT)\b|\bFROM\s*\(", sql, re.I):
        return {}
    projection = match[1].strip()
    if re.fullmatch(r"(?:\w+\.)?\*", projection):
        return {i: name for i, name in enumerate(columns) if re.fullmatch(r"\w[\w ]*", name)}
    if "(" in projection or ")" in projection:
        return {}
    items = projection.split(",")
    if len(items) != len(columns):
        return {}
    fields = {}
    for index, item in enumerate(items):
        field = SOURCE.fullmatch(item.strip())
        if field and (field[2] or field[1]).strip('"').casefold() == columns[index].casefold():
            fields[index] = field[1].strip('"')
    return fields


def cell(value):
    return "" if value is None else str(value)


def natural_key(value):
    return [(0, int(part)) if part.isdecimal() else (1, part.casefold())
            for part in re.split(r"(\d+)", cell(value))]


def finalize(question, trace):
    """Return a copy with provenance for changes. Never modify the supplied trajectory."""
    answer = trace.get("answer")
    if not trace.get("succeeded") or not answer or not answer["rows"] or trace.get("normalization"):
        return trace
    steps = trace["steps"]
    if not steps or steps[-1]["action"] != "answer":
        return trace
    source = steps[-1]["action_input"].get("source_step")
    step = next((s for s in reversed(steps[:-1]) if s["ok"] and
                 s["action"] in {"query_data", "execute_context_sql", "execute_python"}
                 and (source is None or source == s["step_index"])), None)
    if not step or step["action"] == "execute_python":
        return trace
    result = step["observation"]["content"]
    columns, rows = answer["columns"], answer["rows"]
    if result.get("truncated") is not False or len(rows) != len(result["rows"]):
        return trace
    sql = step["action_input"]["sql"]
    direct = direct_fields(sql, result["columns"])
    if not direct:
        return trace
    vectors = [tuple(map(cell, column)) for column in zip(*result["rows"])]
    frequencies = Counter(vectors)
    mapped = []
    for vector in zip(*rows):
        values = tuple(map(cell, vector))
        if not any(values) or frequencies[values] != 1:
            return trace
        index = vectors.index(values)
        if index not in direct:
            return trace
        mapped.append(direct[index])
    if len(mapped) != len(columns) or len(set(k.casefold() for k in mapped)) != len(mapped):
        return trace
    new_names = columns if KEEP_NAMES.search(question) else mapped
    new_rows = rows
    if (re.match(r"\s*SELECT\s+DISTINCT\b", sql, re.I)
            and not re.search(r"\b(order\s+by|limit|offset|fetch)\b", sql, re.I)
            and not KEEP_ORDER.search(question)
            and re.search(r"(?:^id$|_id$|Id$|ID$)", mapped[0])
            and len({cell(r[0]) for r in rows}) == len(rows)
            and all(cell(r[0]) for r in rows)):
        new_rows = sorted(rows, key=lambda r: natural_key(r[0]))
    if new_names == columns and new_rows == rows:
        return trace
    return {
        **trace,
        "answer": {"columns": new_names, "rows": new_rows},
        "normalization": {"source_step": step["step_index"], "original_columns": columns,
                          "sorted_ids": new_rows != rows},
    }
