"""A narrow terminal action for repeated, complete enumerations of unique records."""
from __future__ import annotations

import re

from data_agent_baseline.agents.finalize import KEEP_ORDER, natural_key


def request_for_records(question):
    q = question.lower().strip()
    return bool(
        re.match(r"(?:please )?(?:list|enumerate|show) all\b", q)
        and not KEEP_ORDER.search(q)
        and not re.search(r"\b(names?|dates?|times?|amounts?|values?|attributes?|fields?|"
                          r"details?|columns?|prices?|total|number of|how many|including|"
                          r"include|with their|and|or|along with|plus|also|showing|giving|displaying)\b|[,;]", q)
    )


def candidate(step, question):
    if not step.ok or step.action != "query_data":
        return None
    data = step.observation["content"]
    sql = step.action_input["sql"]
    if (data.get("truncated") is not False or len(data["rows"]) <= 50
            or data.get("row_count") != len(data["rows"])
            or re.search(r"\b(group|having|limit|offset|distinct|union|except|intersect|"
                         r"fetch|qualify|sample|over)\b|[()]", sql, re.I)):
        return None
    match = re.match(r"\s*select\s+(.*?)\s+from\s+(\w+)\s+.*?\bwhere\b(.*)", sql, re.I | re.S)
    if not match or any(num not in re.findall(r"\d+", match[3]) for num in re.findall(r"\d+", question)):
        return None
    table = match[2].lower().removesuffix("s") if len(match[2]) > 5 else match[2].lower()
    if len(table) < 4 or not re.search(rf"\b{re.escape(table)}\w*\b", question, re.I):
        return None
    key_fields = [i for i, name in enumerate(data["columns"])
                  if name.lower().replace("_", "") in {table + "id", match[2].lower() + "id"}]
    if len(key_fields) != 1:
        return None
    index = key_fields[0]
    name = data["columns"][index]
    projections = match[1].split(",")
    if len(projections) != len(data["columns"]) or not re.fullmatch(
        rf"(?:\w+\.)?{re.escape(name)}", projections[index].strip(), re.I
    ):
        return None
    if any(len(row) != len(data["columns"]) for row in data["rows"]):
        return None
    values = [row[index] for row in data["rows"]]
    if (not all(type(v) in (int, str) and str(v).strip() for v in values)
            or len(set(map(str, values))) != len(values)):
        return None
    return name, values, " ".join(sql.split())


def agreed_records(question, steps):
    if len(steps) < 2 or not request_for_records(question):
        return None
    recent = candidate(steps[-1], question)
    if not recent:
        return None
    name, values, sql = recent
    for previous in reversed(steps[:-1]):
        prior = candidate(previous, question)
        if not prior or prior[0] != name:
            continue
        if set(values) != set(prior[1]):
            return None
        if prior[2] != sql:
            return ({"columns": [name], "rows": [[v] for v in sorted(values, key=natural_key)]},
                    [previous.step_index, steps[-1].step_index])
    return None
