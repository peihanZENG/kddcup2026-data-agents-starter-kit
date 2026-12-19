"""Check complete observed evidence after the final answer, without another model call."""
from __future__ import annotations

import math
import re
from types import SimpleNamespace

from data_agent_baseline.agents.enumeration import candidate, request_for_records
from data_agent_baseline.agents.finalize import natural_key


def complete(step):
    if step["action"] != "query_data" or not step["ok"]:
        return False
    data = step["observation"]["content"]
    return data.get("truncated") is False and data.get("row_count") == len(data["rows"]) > 0


def records(question, answer, queries):
    """Project an enumeration only when the submission and both scans agree."""
    if len(queries) < 2 or not request_for_records(question):
        return
    recent = queries[-2:]
    a, b = [candidate(SimpleNamespace(**s), question) for s in recent]
    if not a or not b or a[0] != b[0] or set(a[1]) != set(b[1]):
        return
    if answer["columns"] != recent[-1]["observation"]["content"]["columns"]:
        return
    key = answer["columns"].index(b[0])
    ids = {str(row[key]) for row in answer["rows"]}
    expected = set(map(str, b[1]))
    if ids != expected or len(answer["rows"]) != len(ids):
        return
    if len(answer["columns"]) == 1:
        return
    return ({"columns": [b[0]], "rows": [[v] for v in sorted(b[1], key=natural_key)]},
            {"rule": "verified_enumeration", "sources": [s["step_index"] for s in recent]})


def percentage_projection(question, trace):
    """Keep an existing percentage only when its two auxiliary counts verify it."""
    if (not trace.get("succeeded") or "percentage_projection" in trace
            or not re.fullmatch(r"\s*(?:what|which) percent(?:age)? of\b[^?!.;]+[?.]?\s*",
                                question, re.I)
            or re.search(r"\b(and (?:what|which|how|the|their|its)|also|include|including|alongside|"
                         r"counts?|how many|numbers?|together|plus|both|give|return|show|totals?|headers?)\b", question, re.I)):
        return trace
    answer, steps = trace["answer"], trace["steps"]
    columns = answer["columns"]
    if len(columns) != 3 or len(answer["rows"]) != 1 or not steps or steps[-1]["action"] != "answer":
        return trace
    ref = steps[-1]["action_input"].get("source_step")
    if type(ref) is not int or not 1 <= ref < len(steps):
        return trace
    step = steps[ref - 1]
    if not complete(step) or "/" not in step["action_input"]["sql"]:
        return trace
    source = step["observation"]["content"]
    if source["columns"] != columns or source["rows"] != answer["rows"]:
        return trace
    names = [c.casefold().split("_") for c in columns]
    pct = [i for i, name in enumerate(names) if "percentage" in name or "pct" in name]
    total = [i for i, name in enumerate(names) if "total" in name]
    if len(pct) != 1 or len(total) != 1 or pct == total:
        return trace
    i, j = pct[0], total[0]
    k = 3 - i - j
    value, denominator, numerator = (answer["rows"][0][n] for n in (i, j, k))
    if ("count" not in names[k] or type(denominator) is not int or type(numerator) is not int
            or not denominator or not 0 <= numerator <= denominator
            or type(value) not in (int, float)
            or not math.isclose(value, 100 * numerator / denominator, rel_tol=1e-12)):
        return trace
    return {**trace, "answer": {"columns": [columns[i]], "rows": [[value]]},
            "percentage_projection": {"source_step": ref, "kept_index": i,
                                      "original_columns": columns}}


def reconcile(task, trace):
    if not trace.get("succeeded") or not trace["answer"]["rows"] or "reconciliation" in trace:
        return trace
    queries = [s for s in trace["steps"] if complete(s)]
    if not queries:
        return trace
    answer = trace["answer"]
    try:
        decision = records(task.question, answer, queries)
    except Exception as exc:
        return {**trace, "reconciliation": {"skipped": type(exc).__name__}}
    if not decision:
        return trace
    verified, audit = decision
    return {**trace, "answer": verified, "reconciliation": {
        **audit, "original_answer": answer, "changed": verified != answer}}
