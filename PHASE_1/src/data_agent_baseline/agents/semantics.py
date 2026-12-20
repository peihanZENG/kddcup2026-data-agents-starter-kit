"""Question-level checks and a bounded second look at risky submissions."""
from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

from data_agent_baseline.agents.enumeration import candidate, request_for_records
from data_agent_baseline.agents.runtime import StepRecord
from data_agent_baseline.agents.intent import conflict, drift
from data_agent_baseline.agents.predicates import matching_field, tokens

RATIO = re.compile(r"\b(percentage|percent|ratio|how many times|average|mean|proportion)\b", re.I)
PRECISION = re.compile(r"\b(round(?:ed|ing)?|decimal places?|significant digits?|nearest)\b", re.I)
EXTREME = re.compile(r"\b(lowest|highest|least|most|smallest|largest|maximum|minimum)\b", re.I)
NAMES = re.compile(r"\bfull names?\b", re.I)
QUERY = {"query_data", "execute_context_sql"}


def category_list(question):
    return (re.match(r"^\s*tally the (?:\w+ ){1,4}of (?:the )?\d+(?:th|st|nd|rd)\b",
                     question, re.I)
            and not re.search(r"\b(counts?|frequenc\w*|numbers?|how many|total|times)\b",
                              question, re.I))


def factor(question):
    return re.search(r"\bhow many times\b.*\b(more|greater|higher|larger|less) than\b",
                     question, re.I)


def guidance(question: str) -> str:
    rules = []
    if re.search(r"\b(?:ab)?normal\b", question, re.I):
        rules.append("A normal/abnormal population requires a dataset-wide rule. "
                     "An individual narrative example does not establish a general cutoff. "
                     "Check the documented scope and units, never supply an outside range. "
                     "Count distinct subjects with all requested criteria in one query.")
    if factor(question):
        rules.append("A multiplicative comparison uses a quotient. Identify the requested "
                     "measure and grain for both operands. Do not multiply by 100.")
    if category_list(question):
        rules.append("Check whether the tally asks for a categorical inventory or frequencies. "
                     "Only include a count column when frequencies are requested. "
                     "Verify the ordinal key separately from display order.")
    if RATIO.search(question):
        rules.append("Compute the requested ratio/average directly in SQL. Check both populations "
                     "and units. Count distinct entities before a join multiplies rows. "
                     "For ownership use the actual actor key, not other people's actions on their items.")
        if not PRECISION.search(question):
            rules.append("Keep full numeric precision. No ROUND or display formatting. "
                         "Use DOUBLE instead of DuckDB FLOAT (32-bit). "
                         "For percentages multiply by 100.0 before dividing.")
    if EXTREME.search(question):
        rules.append("Separate the ranking metric from the requested output. Return the requested "
                     "entity or field alone unless the metric is explicitly requested. Check ties.")
    if re.search(r"\b(faster|slower)\b", question, re.I):
        rules.append("Compare completed observations with valid times. Distinguish elapsed "
                     "times from incremental gaps, and divide by the comparison time.")
    if re.search(r"\b\d+(st|nd|rd|th)\b", question, re.I):
        rules.append("For ordinal identifiers use exact components. In SQL LIKE, _ is a "
                     "wildcard; use ends_with for literal suffixes.")
    if NAMES.search(question):
        rules.append("For full names keep given and family names in separate original fields. "
                     "Membership in a table does not imply a particular job title or position.")
    if re.search(r"\bstatus\b", question, re.I):
        rules.append("Distinguish a specific status value from any recorded status. "
                     "Inspect distinct labels and the requested population before filtering. "
                     "IS NOT NULL checks presence only.")
    if re.search(r"\bper (unit|item|piece)\b", question, re.I):
        rules.append("Verify whether price is total; derive per-unit price from quantity if needed.")
    if re.search(r"\b(related|districts?|regions?)\b", question, re.I):
        rules.append("Filter the specified geographic field by the complete place name. "
                     "Do not widen it to unrelated levels or partial place names. "
                     "Check the grain of precomputed averages before averaging again.")
    if re.search(r"\b(list|give|identify)\b", question, re.I) and re.search(
        r"\b(all|every)\b", question, re.I
    ):
        rules.append("List only requested columns. When asked to enumerate records without "
                     "named fields, select the record identifier, not every attribute.")
    return "\nAnswer checks: " + " ".join(rules) if rules else ""


def latest_query(steps):
    for step in reversed(steps):
        if step.ok and step.action in QUERY:
            return step
    return None


def rounded_copy(short, original):
    """Check that the submitted decimal really is a rounded copy of the observed number."""
    try:
        a, b = Decimal(str(short)), Decimal(str(original))
        if not a.is_finite() or not b.is_finite() or a == b:
            return False
        if not -14 <= a.as_tuple().exponent <= -1:
            return False
        return b.quantize(a) == a
    except InvalidOperation:
        return False


def precision_fix(question, payload, steps):
    """Only repair presentation loss for an aligned single-row aggregate projection."""
    if not RATIO.search(question) or PRECISION.search(question):
        return payload
    step = latest_query(steps)
    if step is None or step is not steps[-1]:
        return payload
    result = step.observation["content"]
    sql = step.action_input.get("sql", "")
    if result["truncated"] or not re.search(r"\b(avg|sum|count)\s*\(|/", sql, re.I):
        return payload
    rows, source = payload.get("rows"), result["rows"]
    if not (isinstance(rows, list) and len(rows) == len(source) == 1
            and isinstance(rows[0], list) and len(rows[0]) == len(source[0])):
        return payload
    pairs = list(zip(rows[0], source[0]))
    if any(rounded_copy(a, b) for a, b in pairs) and all(
        str(a) == str(b) or rounded_copy(a, b) for a, b in pairs
    ):
        return {**payload, "rows": [list(source[0])]}
    return payload


def review(question, payload, steps, schema=None):
    """Flag ambiguity. Never reject a verified empty set or a legitimate duplicate twice."""
    if any(s.action == "review_answer" for s in steps):
        return ""
    step = latest_query(steps)
    if not step:
        return ""
    sql = step.action_input.get("sql", "")
    result = step.observation["content"]
    columns = payload.get("columns")
    rows = payload.get("rows")
    if not isinstance(columns, list) or not isinstance(rows, list):
        return ""
    reasons = []
    # An unsuccessful action does not supersede the last complete evidence.
    if next((s for s in reversed(steps) if s.ok), None) is step:
        warning = conflict(question, sql, columns, schema)
        if warning:
            reasons.append(warning)
        mismatch = drift(question, sql, rows, result, steps)
        if mismatch:
            reasons.append(mismatch)
    if category_list(question) and re.search(
        r"partition by[^)]*order by\s+(?:\w+\.)?\w+_id\b", sql, re.I
    ):
        reasons.append("Lexical ID order puts 10 before 2. Verify the numeric suffix and "
                       "apply an exact ordinal filter, separate from first appearance order.")
    if (re.search(r"\b(?:ab)?normal\b", question, re.I)
            and "how many" in question.lower() and steps[-1].action in QUERY
            and not re.search(r"\bcount\s*\(", sql, re.I)):
        reasons.append("Compute the count in SQL with all conditions. Check evidence for "
                       "a population-wide rule before using an assumed threshold.")
    if factor(question) and "/" not in sql and steps[-1].action in QUERY:
        reasons.append("Verify a multiplicative comparison by dividing comparable measures in SQL.")
    if not rows:
        reasons.append("Check source coverage, date format, key types and exact filter values. "
                       "If no evidence matches, keep the empty table.")
    if (len(columns) > 1 and EXTREME.search(question)
            and not re.search(r"\b(and|include|along with)\b", question, re.I)):
        reasons.append("Remove ranking or supporting columns unless requested.")
    if NAMES.search(question) and any(
        re.search(r"full.?name|member.?name", str(c), re.I) for c in columns
    ):
        reasons.append("Verify whether source names have separate fields and preserve them.")
    if re.search(r"\b(position|role|title)\b\s*=", sql, re.I) and not re.search(
        r"\b(position|role|title|rank(?:ed)?|finish(?:ed)?)\b", question, re.I
    ):
        reasons.append("Check for an invented role or position filter.")
    if RATIO.search(question) and not PRECISION.search(question):
        computed = steps[-1].action == "execute_python" and steps[-1].ok
        if not computed and re.search(r"\bround\s*\(|\bas\s+(float|real)\b|::(?:float|real)\b", sql, re.I):
            reasons.append("Recompute in DOUBLE precision with no rounding and preserve the raw value.")
        field = matching_field(question, sql)
        precomputed = field and {"avg", "mean", "average"} & set(tokens(field))
        if not computed and not precomputed and not re.search(r"/|\bavg\s*\(", sql, re.I):
            reasons.append("Check the denominator, units and join grain. Verify the final "
                           "arithmetic with a query rather than mental calculation.")
    if result.get("truncated") and len(rows) >= result["row_count"]:
        reasons.append("The last query was truncated. Verify full coverage and requery if needed.")
    if len(rows) > 20 and len(columns) > 2:
        reasons.append("Check which fields were requested. Preserve all explicitly requested "
                       "columns. Reference a complete source_step instead of copying rows.")
        if (request_for_records(question) and result.get("columns") == columns
                and len(rows) != result.get("row_count") and step.action == "query_data"
                and (key := candidate(step, question))):
            example = {"source_step": step.step_index, "columns": [key[0]]}
            reasons.append("For a list of identifiers only, the complete source supports "
                           + json.dumps(example) + ". Keep any explicitly requested attributes.")
        if (request_for_records(question) and result.get("truncated") is False
                and result.get("row_count") == len(rows) and result.get("rows") == rows
                and result.get("columns") == columns and len(set(columns)) == len(columns)):
            keys = [i for i, c in enumerate(columns) if isinstance(c, str)
                    and re.fullmatch(r"\w+_id", c, re.I)
                    and re.search(rf"\b{re.escape(c[:-3])}\w*\b", question, re.I)
                    and all(r[i] is not None and str(r[i]).strip() for r in rows)
                    and len({str(r[i]) for r in rows}) == len(rows)]
            if len(keys) == 1:
                example = {"source_step": step.step_index, "columns": [columns[keys[0]]]}
                reasons.append("If only record identifiers are needed, use this action_input "
                               "to keep every matching row: " + json.dumps(example))
    return " ".join(reasons)


def review_step(index, response, feedback):
    return StepRecord(
        step_index=index, thought="", action="review_answer", action_input={},
        raw_response=response, ok=True,
        observation={"ok": True, "tool": "review_answer", "content": {
            "status": "candidate not yet submitted",
            "check": feedback,
            "next": "Correct the answer or confirm it by submitting again with answer.",
        }},
    )
