"""Conservative checks on simple numeric predicates, without executing model SQL."""
import json
import re
from decimal import Decimal, InvalidOperation
from functools import lru_cache

BOUND = re.compile(
    r"\b(exceeds?|above|over|more than|greater than|below|less than|under|at least|at most)"
    r"\s+(-?\d+(?:\.\d+)?)(?![\w%]|[.,]\d)", re.I)
OPS = {"COMPARE_GREATERTHAN": ">", "COMPARE_LESSTHAN": "<",
       "COMPARE_GREATERTHANOREQUALTO": ">=", "COMPARE_LESSTHANOREQUALTO": "<="}
REVERSE = {">": "<", "<": ">", ">=": "<=", "<=": ">="}


def tokens(name):
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).casefold()
    return tuple(re.findall(r"[a-z0-9]+", words))


def bound(question):
    matches = list(BOUND.finditer(question))
    if len(matches) != 1 or re.search(r"\b(?:not|no|never|except|unless|excluding)\b", question, re.I):
        return
    match = matches[0]
    op = {"below": "<", "less than": "<", "under": "<", "at least": ">=",
          "at most": "<="}.get(match[1].lower(), ">")
    return op, Decimal(match[2])


def conjuncts(node):
    """Only top-level conjuncts. A subquery or one OR branch is not a global filter."""
    if node.get("type") == "CONJUNCTION_AND":
        for child in node["children"]:
            yield from conjuncts(child)
    else:
        yield node


def comparison(node):
    op = OPS.get(node.get("type"))
    if not op:
        return
    left, right = node["left"], node["right"]
    if left.get("class") == "CONSTANT":
        left, right, op = right, left, REVERSE[op]
    if left.get("class") == "CAST":
        left = left["child"]
    if left.get("class") != "COLUMN_REF" or right.get("class") != "CONSTANT":
        return
    literal = right["value"]
    if literal.get("is_null") or literal["type"]["id"] == "VARCHAR":
        return
    scale = literal["type"].get("type_info", {}).get("scale", 0)
    value = Decimal(str(literal["value"])).scaleb(-scale)
    yield left["column_names"][-1], op, value


@lru_cache(maxsize=64)
def outer_filter(sql):
    """None signals unsupported syntax. Cache only parsed predicates in this worker."""
    import duckdb

    try:
        with duckdb.connect(config={"threads": 1, "enable_external_access": False}) as db:
            encoded = db.execute(
                "SELECT json_serialize_sql(?, skip_empty:=true, skip_null:=true)", [sql]
            ).fetchone()[0]
        tree = json.loads(encoded)
        if tree.get("error") or len(tree["statements"]) != 1:
            return
        node = tree["statements"][0]["node"]
        if node.get("type") != "SELECT_NODE":
            return
        return node.get("where_clause", {})
    except (duckdb.Error, KeyError, IndexError, ValueError, TypeError, InvalidOperation, RecursionError):
        return


def predicates(sql):
    where = outer_filter(sql)
    if where is None:
        return
    try:
        return tuple(item for term in conjuncts(where) for item in comparison(term))
    except (KeyError, IndexError, ValueError, TypeError, InvalidOperation, RecursionError):
        return


def presence_fields(question):
    """Only explicit nonblank populations. An unrelated equality is not a conflict."""
    fields = set()
    for m in re.finditer(
        r"\b(?:non[ -]?(?:blank|empty|null)|any recorded)\s+"
        r"((?:[a-z]+\s+){0,2}[a-z]+)\b", question, re.I
    ):
        for word in m[1].lower().split():
            if word in {"were", "are", "with", "and", "was", "is", "who", "that", "in", "of"}:
                break
            if word.endswith("ses"):
                fields.add(word[:-2])
            fields.update((word, word.removesuffix("s")))
    return fields


def restricted_presence(question, sql):
    cues = presence_fields(question)
    if not cues:
        return False
    # Limit the warning to a direct string equality in the outer WHERE.
    node = outer_filter(sql)
    if not node:
        return False
    for term in conjuncts(node):
        if term.get("type") != "COMPARE_EQUAL":
            continue
        left, right = term["left"], term["right"]
        if right.get("class") == "COLUMN_REF":
            left, right = right, left
        field = tokens(left["column_names"][-1]) if left.get("class") == "COLUMN_REF" else ()
        if (field and right.get("class") == "CONSTANT"
                and right.get("value", {}).get("type", {}).get("id") == "VARCHAR"
                and field[-1] in cues):
            return True
    return False


def matching_field(question, sql):
    target = bound(question)
    if target:
        for name, op, value in predicates(sql) or ():
            if target == (op, value):
                return name


def metric_candidates(question, schema):
    """Rank actual field names by lexical evidence. Do not invent abbreviations."""
    match = BOUND.search(question)
    if not match:
        return []
    # A quantified plural noun typically constrains a group size, not its display fields.
    if re.match(r"\s+[a-z]{2,}s\b", question[match.end():], re.I):
        return []
    prefix = question[:match.start()]
    cues = set(tokens(prefix)[-7:]) - {"the", "of", "in", "for", "and", "where", "with", "is"}
    scored = []
    for table, fields in schema.items():
        for field in fields:
            words = set(tokens(field))
            if words <= {"number", "value", "amount", "total", "count", "average"}:
                continue
            score = len(words & cues)
            if "avg" in words and cues & {"average", "mean"}:
                score += 1
            if (score and re.fullmatch(r"[\w ]+", field)
                    and not words & {"name", "id", "code"}):
                scored.append((score, table, field))
    best = max((n for n, _, _ in scored), default=0)
    return [(t, f) for n, t, f in scored if n == best]
