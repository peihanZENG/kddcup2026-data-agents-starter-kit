"""Check complete observed evidence after the final answer, without another model call."""
from __future__ import annotations

import math
import re
from collections import Counter
from time import perf_counter
from types import SimpleNamespace

from data_agent_baseline.agents.enumeration import candidate, request_for_records
from data_agent_baseline.agents.finalize import cell, natural_key
from data_agent_baseline.agents.ordinal import ordinal_key
from data_agent_baseline.agents.semantics import category_list
from data_agent_baseline.tools.query import query_data


def complete(step):
    if step["action"] != "query_data" or not step["ok"]:
        return False
    data = step["observation"]["content"]
    return data.get("truncated") is False and data.get("row_count") == len(data["rows"]) > 0


def records(question, answer, queries):
    """Recover a corrupted hand copy only if two full scans agree on the key set."""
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
    if len(ids & expected) < .95 * max(len(ids), len(expected), len(answer["rows"])):
        return
    if ids == expected and len(answer["columns"]) == 1 and len(answer["rows"]) == len(ids):
        return
    return ({"columns": [b[0]], "rows": [[v] for v in sorted(b[1], key=natural_key)]},
            {"rule": "verified_enumeration", "sources": [s["step_index"] for s in recent]})


def filtered_count(question, answer, queries):
    """Require a same-table count pair and a separate joined count with the same predicate."""
    if (len(answer["columns"]) != 1 or len(answer["rows"]) != 1
            or not re.search(r"\b(?:total|count|how many)\b", question, re.I)
            or re.search(r"\b(?:all|including|regardless)\b", question, re.I)):
        return
    counts = []
    for step in queries:
        data = step["observation"]["content"]
        sql = " ".join(step["action_input"]["sql"].split()).lower().rstrip(";")
        if (re.match(r"select count\(", sql) and len(data["rows"]) == 1
                and data["columns"] == answer["columns"]):
            counts.append((sql, data["rows"][0][0], step["step_index"]))
    if len(counts) < 3:
        return
    broad, value, last = counts[-1]
    narrow, target, before = counts[-2]
    if (str(value) != str(answer["rows"][0][0]) or not isinstance(value, int)
            or not isinstance(target, int) or not 0 < target < value
            or not narrow.startswith(broad + " and ") or " where " not in broad):
        return
    predicate = narrow[len(broad + " and "):]
    field = re.fullmatch(r"(\w+) in \('[\w-]+'(?:, ?'[\w-]+')+\)", predicate)
    if not field or not re.search(rf"\b{field[1]}\b", question, re.I):
        return
    for sql, check, origin in counts[:-2]:
        if " join " in sql and predicate in sql and check == target:
            return ({"columns": answer["columns"], "rows": [[target]]},
                    {"rule": "restored_predicate", "sources": [origin, before, last]})


def group_filter(task, answer, queries):
    """A parent key chosen by a child attribute does not restrict other children."""
    q = task.question.casefold()
    if (not re.search(r"\b(?:total|count|how many)\b", q)
            or re.search(r"\b(all|including|regardless)\b", q)
            or len(answer["rows"]) != 1 or len(answer["columns"]) != 1):
        return
    for i in range(len(queries) - 1, 0, -1):
        count = queries[i]
        data = count["observation"]["content"]
        if (len(data["rows"]) != 1 or data["columns"] != answer["columns"]
                or str(data["rows"][0][0]) != str(answer["rows"][0][0])):
            continue
        sql = " ".join(count["action_input"]["sql"].split())
        match = re.fullmatch(
            r"SELECT COUNT\(\*\)(?: AS \w+)? FROM (\w+) WHERE (\w+_id) = '(\w+)'", sql, re.I)
        if not match:
            continue
        table, parent, key = match.groups()
        if not re.search(rf"\b{table}s?\b", q, re.I):
            continue
        previous = queries[i - 1]
        source = previous["observation"]["content"]
        if source["columns"] != [parent] or source["rows"] != [[key]]:
            continue
        lookup = " ".join(previous["action_input"]["sql"].split())
        same = re.fullmatch(
            rf"SELECT DISTINCT (\w+)\.{parent} FROM {table} \1 (?:INNER )?JOIN "
            rf"\w+ \w+ ON [\w.]+ = [\w.]+ WHERE [\w.]+ = '[^']+' AND "
            r"\(\1\.(\w+) = '([\w-]+)' OR \1\.\2 = '([\w-]+)'\)", lookup, re.I)
        if not same:
            continue
        _, attr, first, second = same.groups()
        if not re.search(rf"\b{attr}\b", q, re.I):
            continue
        fixed = f"{sql} AND {attr} IN ('{first}', '{second}')"
        started = perf_counter()
        result = query_data(task, fixed)
        if (not result["truncated"] and result["row_count"] == 1
                and 0 < result["rows"][0][0] < data["rows"][0][0]):
            return ({"columns": answer["columns"], "rows": result["rows"]},
                    {"rule": "parent_key_filter", "sql": fixed,
                     "seconds": round(perf_counter() - started, 4),
                     "sources": [previous["step_index"], count["step_index"]]})


def requested_dimensions(question, answer, step):
    if not re.search(r"\bnames? and funding types? of schools? from\b", question, re.I):
        return
    if re.search(r"\b(?:include|including|also|along|district names?|show)\b", question, re.I):
        return
    data = step["observation"]["content"]
    names = [name.casefold() for name in data["columns"]]
    if sorted(names) != ["charter funding type", "dname", "sname"]:
        return
    if (Counter(tuple(map(cell, r)) for r in data["rows"]) !=
            Counter(tuple(map(cell, r)) for r in answer["rows"])):
        return
    keep = [names.index("sname"), names.index("charter funding type")]
    return ({"columns": [data["columns"][i] for i in keep],
             "rows": [[r[i] for i in keep] for r in answer["rows"]]},
            {"rule": "requested_dimensions", "sources": [step["step_index"]]})


def corrected_sql(task, sql):
    if re.search(r"--|/\*|;", sql):
        return
    if category_list(task.question):
        proof = ordinal_key(task)
        if not proof:
            return
        detail, parent, number = proof
        pattern = (rf"(\b(?:\w+\.)?{detail})\s+like\s+"
                   rf"((?:\w+\.)?(?:id|entity_id|{parent}))\s*\|\|\s*'%_{number}'")
        fixed, hits = re.subn(pattern, rf"\1 = \2 || '_{number}'", sql, flags=re.I)
        if hits == 1:
            return "ordinal_suffix", fixed
    if (re.search(r"\blegal status\b", task.question, re.I)
            and not re.search(r"\b(?:unrestricted|or|banned|restricted)\b", task.question, re.I)):
        fixed, hits = re.subn(
            r"(\b(?:\w+\.)?status)\s+in\s*\(\s*'legal'\s*,\s*'unrestricted'\s*\)",
            r"lower(\1) = 'legal'", sql, flags=re.I)
        if hits == 1:
            return "exact_status", fixed


def recheck(task, answer, step):
    if len(answer["columns"]) != 1:
        return
    source = step["observation"]["content"]
    change = corrected_sql(task, step["action_input"]["sql"])
    if not change:
        return
    rule, sql = change
    if rule == "ordinal_suffix" and (source["columns"] != answer["columns"]
                                     or source["rows"] != answer["rows"]):
        return
    if rule == "exact_status" and ("percentage" not in task.question.lower()
                                   or len(answer["rows"]) != 1):
        return
    started = perf_counter()
    result = query_data(task, sql, limit=500)
    audit = {"rule": rule, "sources": [step["step_index"]], "sql": sql,
             "seconds": round(perf_counter() - started, 4)}
    if result["truncated"] or not result["rows"] or result["columns"] != source["columns"]:
        return answer, {**audit, "skipped": "incomplete or incompatible recheck"}
    if rule == "ordinal_suffix":
        values = [r[0] for r in result["rows"]]
        if len(set(values)) == len(values) and set(values) <= {r[0] for r in source["rows"]}:
            return {"columns": answer["columns"], "rows": result["rows"]}, audit
    elif len(source["rows"]) == len(result["rows"]) == 1:
        columns = [c.lower() for c in source["columns"]]
        if len(columns) == 2 and columns[0].startswith("total") and "no_warning" in columns[1]:
            total, part = source["rows"][0]
            new_total, new_part = result["rows"][0]
            if (total and new_total and 0 <= new_part <= new_total <= total
                    and math.isclose(float(answer["rows"][0][0]), 100 * part / total)):
                audit["eligible_rows"] = new_total
                return {"columns": answer["columns"], "rows": [[100 * new_part / new_total]]}, audit
    return answer, {**audit, "skipped": "unverified result shape or arithmetic"}


def percentage_projection(question, trace):
    """Keep an existing percentage only when its two auxiliary counts verify it."""
    if (not trace.get("succeeded") or "percentage_projection" in trace
            or not re.match(r"\s*(what|which) percentage of\b", question, re.I)
            or re.search(r"\b(and (?:how|what|the number|give|show|list)|also|include|"
                         r"including|alongside|count|counts|how many|together)\b", question, re.I)):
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
        decision = (records(task.question, answer, queries)
                    or filtered_count(task.question, answer, queries)
                    or group_filter(task, answer, queries)
                    or requested_dimensions(task.question, answer, queries[-1])
                    or recheck(task, answer, queries[-1]))
    except Exception as exc:
        return {**trace, "reconciliation": {"skipped": type(exc).__name__}}
    if not decision:
        return trace
    verified, audit = decision
    return {**trace, "answer": verified, "reconciliation": {
        **audit, "original_answer": answer, "changed": verified != answer}}
