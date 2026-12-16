"""Resolve explicit, task-local references without changing result order or multiplicity."""


def resolve_answer(payload, steps):
    if "source_step" not in payload:
        return payload
    source = payload["source_step"]
    if type(source) is not int or not 1 <= source <= len(steps):
        raise ValueError("source_step must identify a previous step in this task")
    if "rows" in payload:
        raise ValueError("Use either source_step or literal rows")
    step = steps[source - 1]
    if (step.step_index != source or not step.ok
            or step.action not in {"query_data", "execute_context_sql"}):
        raise ValueError("Reference a successful query_data or execute_context_sql result")
    result = step.observation["content"]
    if result.get("truncated") is not False:
        raise ValueError("Incomplete result. Requery with a higher return limit or aggregate.")
    fields = result["columns"]
    rows = result["rows"]
    if result.get("row_count") != len(rows) or any(len(r) != len(fields) for r in rows):
        raise ValueError("Inconsistent source table")
    columns = payload.get("columns", fields)
    if not isinstance(columns, list) or not columns or not all(isinstance(c, str) for c in columns):
        raise ValueError("Expected a non-empty list of column names")
    if len(set(columns)) != len(columns) or any(fields.count(c) != 1 for c in columns):
        raise ValueError("Select unique source column names or requery using SQL aliases")
    indices = [fields.index(c) for c in columns]
    return {"columns": columns, "rows": [[row[i] for i in indices] for row in rows]}
