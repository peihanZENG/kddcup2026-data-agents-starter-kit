"""Task-local hints. Never generate a join, literal or business rule from a topic."""
import re

from data_agent_baseline.agents.finalize import KEEP_ORDER
from data_agent_baseline.agents.predicates import (
    bound, matching_field, metric_candidates, predicates, restricted_presence, tokens,
)


def input_order(q):
    return (re.match(r"(?:please )?list\b", q) and not KEEP_ORDER.search(q)
            and not re.search(r"\b(id|identifier|distinct|unique|average|total|count|percentage|by|group|ratio)\b", q))


def schema_roles(question, schema):
    """Return only competing physical columns and roles evidenced by the question."""
    q = question.casefold()
    words = set(tokens(q))
    for table, columns in schema.items():
        noun = table.lower().removesuffix("s")
        if not re.fullmatch(r"\w+", noun) or not {noun, table.lower()} & words:
            continue
        for field in columns:
            term = field.lower()
            if not re.fullmatch(r"[a-z]+", term) or term not in words or term == "id":
                continue
            other = [f"{t}.{c}" for t, cols in schema.items() for c in cols
                     if t != table and c.lower() == term]
            if other and re.search(
                rf"\b(?:{term} of (?:the )?{noun}|{noun}(?:'s)? {term})\b", q
            ):
                yield table, field, other


def actor_keys(question, schema):
    if not re.search(r"\b(his|her|their|own|cast)\b", question, re.I) or re.search(
        r"\b(received|earned|on|for their)\b", question, re.I
    ):
        return []
    words = set(tokens(question))
    keys = []
    for table, cols in schema.items():
        if not set(tokens(table)) & words:
            continue
        for col in cols:
            parts = tokens(col)
            if parts[-1:] == ("id",) and len(parts) > 1 and (
                parts[-2] in words or parts[-2] in {"actor", "author", "owner", "user"}
            ):
                keys.append((table, col))
    return keys if len({t for t, _ in keys}) >= 2 else []


def derived_fields(question, schema):
    """Prefer a unique verb stem supported by a real column, e.g. rated -> rate."""
    stems = set()
    for word in tokens(question):
        if len(word) > 4 and word.endswith("ed"):
            stems.update((word[:-2], word[:-1]))
    return [f"{t}.{c}" for t, cols in schema.items() for c in cols
            if c.casefold() in stems and len(c) > 2]


def grouping_field(question, schema):
    """Only use an explicitly named grouping dimension with one physical match."""
    q = question.casefold()
    if not re.search(r"\b(total|sum|average|mean|count|how many)\b", q):
        return
    dimensions = re.findall(r"\b(?:by|each|per)\s+([a-z]+)\b", q)
    dimensions += re.findall(r"\bthe\s+([a-z]+)\s+of\b", q)
    matches = [(t, c) for t, cols in schema.items() for c in cols
               if c.casefold() in dimensions and c.casefold() not in
               {"id", "number", "count", "total", "average", "amount", "sum", "value"}]
    if len(matches) == 1:
        return matches[0]


def intent(question, inventory, schema=None):
    schema = schema or {}
    q = question.casefold()
    hints = []
    if input_order(q):
        hints.append("Use a direct projection in input order unless the question requires "
                     "sorting, grouping or deduplication.")
    if (re.search(r"\b(lowest|smallest|minimum) cost\b", q) and "cost=" in inventory
            and not re.search(r"\b(combined|overall|sum|total|average|net)\b", q)):
        hints.append("Check detail grain and ties on MIN(cost) before aggregating.")
    if re.search(r"\b\d+:\d\d:\d\d\b", q) and re.search(r'\b\d+:\d\d\.\d+', inventory):
        hints.append("The question gives whole seconds. Check fractional parts, leading "
                     "zero hours and all matches within the specified precision.")
    if len(derived := derived_fields(question, schema)) == 1:
        hints.append(f"Check the literal field {derived[0]} for the requested condition "
                     "before substituting a different ordering or result column.")
    if pair := grouping_field(question, schema):
        hints.append(f"Check {pair[0]}.{pair[1]} as the requested grouping attribute. "
                     "Verify its owning table and join before aggregating.")
    for table, field, other in schema_roles(q, schema):
        hints.append(f"Check ownership of {table}.{field} versus {', '.join(other[:3])}. "
                     "A related record's value may differ. Verify the join key.")
    if keys := actor_keys(q, schema):
        hints.append("Check actor keys " + ", ".join(f"{t}.{c}" for t, c in keys[:6])
                     + ". Separate actions performed from actions received. Compute "
                     "independent counts before joining one-to-many relations.")
    if bound(q) and len(candidates := metric_candidates(question, schema)) == 1:
        table, field = candidates[0]
        op, value = bound(q)
        hints.append(f"Candidate comparison {table}.{field} {op} {value}. Verify units "
                     "and entity grain before using a precomputed value or averaging again. "
                     "Preserve the comparison when joining requested fields.")
    if re.search(r"\bper (unit|piece|item)\b", q):
        hints.append("Check whether the measure is already per unit. For a derived price "
                     "divide by the actual quantity, excluding undefined denominators.")
    if re.search(r"\b(?:average|mean) (?:daily|monthly|annual|yearly)\b", q):
        hints.append("Verify period coverage, per-entity versus population totals and "
                     "partial periods against the metric definition.")
    if re.search(r"\b(?:total|sum)\b", q):
        fields = [(t, c) for t, cols in schema.items() for c in cols
                  if c.lower() in {"type", "category", "approved", "cost", "amount"}]
        if len({t for t, _ in fields}) > 1 and re.search(r"\b(?:type|category|approved)\b", q):
            hints.append("Verify grouping, eligibility and actual versus allocated amounts "
                         "against " + ", ".join(f"{t}.{c}" for t, c in fields[:10]) + ".")
    return "\nSchema checks: " + " ".join(hints[:5]) if hints else ""


def missing_bound(question, sql, schema=None):
    if not (target := bound(question)) or not schema:
        return ""
    candidates = metric_candidates(question, schema)
    if len(candidates) != 1 or predicates(sql) is None:
        return ""
    table, field = candidates[0]
    if not re.search(rf"\b{re.escape(table)}\b", sql, re.I):
        return ""
    if any(name.casefold() == field.casefold() and (op, val) == target
           for name, op, val in predicates(sql)):
        return ""
    return f"{table}.{field} {target[0]} {target[1]}"


def conflict(question, sql, columns, schema=None):
    """Offer review, never mutate the query. Abstain on ambiguous schema bindings."""
    schema = schema or {}
    q = question.casefold()
    s = re.sub(r"'(?:''|[^'])*'|--[^\n]*|/\*.*?\*/", " ", sql, flags=re.S).lower().replace('"', '')
    if restricted_presence(question, sql):
        return ("Check the population. A nonempty field can have many values. Verify all "
                "eligible labels before restricting it to one value.")
    used = set(re.findall(r"\w+", s))
    for table, field, _ in schema_roles(q, schema):
        if field.lower() in used and table.lower() not in used:
            return f"Check whether the requested attribute belongs to {table}.{field}."
    if "group" in used and (pair := grouping_field(question, schema)):
        table, field = pair
        grouping = re.split(r"\bgroup\s+by\b", s)[-1]
        if (not re.search(r"^\s*\d", grouping) and field.lower() not in
                set(re.findall(r"\w+", re.sub(r"\bas\s+\w+", "", s)))):
            return (f"Verify the grouping field {table}.{field}. Renaming a different "
                    "attribute or grouping by a description can split totals incorrectly.")
    keys = actor_keys(question, schema)
    if keys and all(t.lower() in used for t, _ in keys):
        missing = [f"{t}.{c}" for t, c in keys if c.lower() not in used]
        if missing:
            return "Distinguish actor and recipient. Check " + ", ".join(missing[:4])
    if re.search(r"\b(?:where|having)\b", s) and (check := missing_bound(q, sql, schema)):
        note = f"Check comparison {check} at the requested grain. Verify any equivalent filter."
        if re.search(r"\bavg\s*\(\s*(?:\w+\.)?(?:avg|mean|average)\w*", s):
            note += (" An average of precomputed averages changes the grain and weighting. "
                     "Compare filtering individual entities to filtering groups. If the stored "
                     "measure is at the requested grain, compare it directly before joining.")
        if "or" in used and len(re.findall(r"\bi?like\b", s)) >= 2:
            note += (" Verify each alternative name match against the requested scope. "
                     "Matching other attributes too can broaden the population.")
        return note
    if (re.search(r"\bapproved\b", q) and "approved" not in used and "sum" in used
            and not re.search(r"\b(?:not|unapproved|regardless|any)\b", q)):
        return "Verify the approval filter and whether the measure represents actual expenditure."
    if ("type" in tokens(q) and "category" not in tokens(q) and "category" in used
            and "sum" in used and not re.search(r"\btype\b", re.sub(r"\bas\s+type\b", "", s))):
        return "Check the requested type against the grouping field. An alias cannot change meaning."
    if (re.search(r"\bcount\s*\(", s) and re.search(r"\b\w+_id\s+in\s*\(\s*select\b", s)
            and not re.search(r"\b(all|including|any|regardless)\b", q)):
        return ("A parent key selected by a child condition admits other children too. "
                "Verify which rows should be counted and check duplicates.")
    if re.search(r"\b(?:average|mean)\b", q) and "or" in used and re.search(
        r"\bcount\s*\(\s*(?!distinct\b)\w+", s
    ):
        return ("Check whether alternative join paths duplicate the same entity. Compare "
                "COUNT with COUNT(DISTINCT key) per group before averaging, using the "
                "actual identifier of the counted item.")
    if (len(columns) == 1 and tokens(str(columns[0]))[-1:] == ("id",)
            and (used & {"text", "body", "content"} or any(
                table.lower() in used and table.lower().removesuffix("s") in tokens(q)
                and any(c.lower() in {"text", "body", "content"} for c in fields)
                for table, fields in schema.items()))
            and not re.search(r"\b(id|identifier|number|count|author)\b", q)):
        return ("Verify whether the requested output is the actual text or its identifier. "
                "If text was requested, use source_step and select its exact column.")
    return ""


def carried_filter(sql, question, steps):
    """Was the bound enforced when selecting this exact, complete set of keys?"""
    for match in re.finditer(r"\b(\w*id)\s+in\s*\(([\d,\s']+)\)", sql, re.I):
        literals = [x.strip().strip("'") for x in match[2].split(",")]
        if not all(v.isdigit() for v in literals):
            continue
        for step in reversed(steps):
            if (not step.ok or step.action not in {"query_data", "execute_context_sql"}
                    or not matching_field(question, str(step.action_input.get("sql", "")))):
                continue
            data = step.observation.get("content", {})
            if (data.get("truncated") is False and data.get("row_count") == len(data["rows"]) == len(literals)
                    and [c.lower() for c in data["columns"]] == [match[1].lower()]
                    and len(set(literals)) == len(literals)
                    and set(literals) == {str(r[0]) for r in data["rows"]}):
                return True
    return False


def drift(question, sql, rows, result, steps):
    """Detect discarded time matches, copied extra rows and lost comparison filters."""
    size = result.get("row_count")
    if not size or result.get("truncated"):
        return ""
    if re.search(r"\b\d+:\d\d:\d\d\b", question) and 0 < len(rows) < size:
        return ("Check all matches within the requested second. If the last query already "
                "filtered to this interval, submit ALL matching rows via source_step and "
                "only the requested entity's column, without literal rows.")
    if (len(rows) > size and size > 1 and re.search(r"\bwhere\b", sql, re.I)
            and not re.search(r"\b(union|limit|offset)\b", sql, re.I)):
        return ("Your answer exceeds the complete filtered result. Do not mix earlier search "
                "rows into it. Use source_step and exact columns of the final query.")
    if bound(question) and not matching_field(question, sql):
        if carried_filter(sql, question, steps):
            return ""
        if any(s.ok and s.action in {"query_data", "execute_context_sql"}
               and matching_field(question, str(s.action_input.get("sql", ""))) for s in steps):
            return ("An earlier numeric threshold may have disappeared from the final query. "
                    "Verify the bound at the grain of each returned entity.")
    return ""
