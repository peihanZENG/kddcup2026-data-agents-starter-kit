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


def comparisons(node):
    """Only top-level conjuncts. A subquery or one OR branch is not a global filter."""
    if node.get("type") == "CONJUNCTION_AND":
        for child in node["children"]:
            yield from comparisons(child)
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
def predicates(sql):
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
        return tuple(comparisons(node.get("where_clause", {})))
    except (duckdb.Error, KeyError, IndexError, ValueError, TypeError, InvalidOperation, RecursionError):
        return


def matching_field(question, sql):
    target = bound(question)
    if target:
        for name, op, value in predicates(sql) or ():
            if target == (op, value):
                return name


def metric_candidates(question, schema):
    """Rank actual field names by lexical evidence. Do not invent abbreviations."""
    prefix = BOUND.split(question, maxsplit=1)[0]
    cues = set(tokens(prefix)[-7:]) - {"the", "of", "in", "for", "and", "where", "with", "is"}
    scored = []
    for table, fields in schema.items():
        for field in fields:
            words = set(tokens(field))
            score = len(words & cues)
            if "avg" in words and cues & {"average", "mean"}:
                score += 1
            if (score and re.fullmatch(r"[\w ]+", field)
                    and not words & {"name", "id", "code"}):
                scored.append((score, table, field))
    best = max((n for n, _, _ in scored), default=0)
    return [(t, f) for n, t, f in scored if n == best]
