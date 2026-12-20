"""Final checks using only a complete, observed query in the current trace."""
import re
from collections import Counter
from decimal import Decimal, DecimalException
from types import SimpleNamespace

from data_agent_baseline.agents.enumeration import candidate, request_for_records
from data_agent_baseline.agents.finalize import KEEP_NAMES, cell, natural_key
from data_agent_baseline.agents.semantics import factor


def ratio_field(columns, rows):
    names = [c.casefold() for c in columns]
    ratios = [i for i, name in enumerate(names) if name == "ratio" or name.endswith("_ratio")]
    if (len(rows) != 1 or len(names) != 3 or len(ratios) != 1
            or sum(c.endswith(("_total", "_amount")) for c in names) != 2):
        return None
    pos = ratios[0]
    try:
        values = [Decimal(str(v)) for v in rows[0]]
        a, b = [v for i, v in enumerate(values) if i != pos]
        if not all(v.is_finite() for v in values) or not b:
            return None
        if abs(a / b - values[pos]) <= Decimal("1e-14") * abs(values[pos]):
            return pos
    except DecimalException:
        return None


def period_metric(question, columns, rows, steps, ref):
    match = re.search(
        r"\b(?:give|return|report|provide) (?:their|the) (\w+)(?: status)? (?:in|during|for) (?:the )?"
        r"[a-z]+ (?:of )?\d{4}\s*[?.]?$", question, re.I)
    if (not match or len(columns) < 2 or re.search(
            r"\b(and|include|along|also|show|list|both|with|plus|return|give|provide|"
            r"report|display|identifiers?|ids|keys?|dates?)\b", question[:match.start()], re.I)):
        return None
    names = [c.casefold() for c in columns]
    field = match[1].casefold()
    if (names.count(field) != 1 or any(
            c != field and not re.fullmatch(r"(?:\w+_id|id|date|year_?month)", c)
            and not re.fullmatch(r"\w+(?:ID|Id)", columns[i])
            for i, c in enumerate(names))):
        return None
    # Verify complete tuples, including entity keys. A later spot check can have fewer rows.
    tuples = Counter(tuple(map(cell, row)) for row in rows)
    for step in reversed(steps):
        if (not step["ok"] or step["action"] not in {"query_data", "execute_context_sql"}
                or (ref is not None and ref != step["step_index"])):
            continue
        data = step["observation"]["content"]
        fields = [c.casefold() for c in data["columns"]]
        if (data.get("truncated") is not False or data.get("row_count") != len(rows)
                or len(set(names)) != len(names) or any(fields.count(c) != 1 for c in names)):
            continue
        positions = [fields.index(c) for c in names]
        if Counter(tuple(cell(r[i]) for i in positions) for r in data["rows"]) == tuples:
            return names.index(field), step["step_index"]
    return None


def verify(question, trace):
    """Only alter order or remove auxiliary fields. Never add or infer cell values."""
    answer = trace["answer"]
    columns, rows = answer["columns"], answer["rows"]
    steps = trace.get("steps")
    if not steps or steps[-1]["action"] != "answer" or not rows or KEEP_NAMES.search(question):
        return trace
    ref = steps[-1]["action_input"].get("source_step")
    metric = period_metric(question, columns, rows, steps[:-1], ref)
    if metric:
        index, origin = metric
        return {**trace, "answer": {"columns": [columns[index]],
                                     "rows": [[r[index]] for r in rows]},
                "projection": {"source_step": origin, "original_columns": columns,
                               "kept_indexes": [index]}}
    source = next((s for s in reversed(steps[:-1])
                   if s["action"] in {"query_data", "execute_python", "execute_context_sql"}
                   and (ref is None or s["step_index"] == ref)), None)
    if not source or not source["ok"] or source["action"] == "execute_python":
        return trace
    result = source["observation"]["content"]
    if (result.get("truncated") is not False or result.get("row_count") != len(rows)
            or len(result["rows"]) != len(rows) or len(set(columns)) != len(columns)):
        return trace
    audit = {"source_step": source["step_index"], "original_columns": columns}
    sql = source["action_input"]["sql"]
    if len(columns) == 1 and ref and request_for_records(question):
        if re.search(r"\border\s+by\b", sql, re.I):
            return trace
        proof = candidate(SimpleNamespace(**source), question)
        if not proof or columns != [proof[0]] or rows != [[v] for v in proof[1]]:
            return trace
        ordered = sorted(rows, key=lambda r: natural_key(r[0]))
        if ordered == rows:
            return trace
        return {**trace, "answer": {**answer, "rows": ordered},
                "projection": {**audit, "sorted_ids": True}}
    keep = None
    if (factor(question) and not re.search(r"\b(and|also|include|both|show|along)\b", question, re.I)
            and "/" in sql and columns == result["columns"] and rows == result["rows"]):
        keep = ratio_field(columns, rows)
    match = re.fullmatch(
        r"what is (?:his|her|their|the) (\w+) of the (\w+) (?:who|that|whose) [^?]+[?]?",
        question.strip(), re.I,
    )
    if (match and len(columns) == 2 and not re.search(
            r"\b(and|name|also|include|both|show|along|with)\b", question, re.I)):
        field, subject = [s.casefold() for s in match.groups()]
        names = [c.casefold() for c in columns]
        if sorted(names) == sorted([field, subject + "_name"]):
            keep = names.index(field)
    if keep is None or result["columns"].count(columns[keep]) != 1:
        return trace
    j = result["columns"].index(columns[keep])
    if not all(cell(r[keep]) == cell(s[j]) for r, s in zip(rows, result["rows"])):
        return trace
    return {**trace, "answer": {"columns": [columns[keep]], "rows": [[r[keep]] for r in rows]},
            "projection": {**audit, "kept_indexes": [keep]}}
