"""Drop only demonstrated filter fields from an otherwise explicit request."""
import re

from data_agent_baseline.agents.verified import verify

REQUEST = re.compile(
    r"(?:please )?(?:identify|provide|write|return|give|list|what is|what are) "
    r"(?:the )?(?P<field>[a-z]+(?: [a-z]+){0,3}) of (?:the |each |a |an )?"
    r"(?P<subject>[a-z]+)\b(?P<rest>[^.?!;]*)[.?!]?", re.I,
)
ADDITION = re.compile(
    r"\s+and (?:include|provide|give|return|show|list) (?:the )?"
    r"(?P<field>[a-z]+(?: [a-z]+){0,2}?)(?: of (?:it|them))?$", re.I,
)


def words(text):
    return re.findall(r"\w+", text.casefold().replace("_", " "))


def field_indexes(field, names):
    target = words(field)
    if target in names:
        return [names.index(target)]
    if target == ["full", "name"]:
        for family in (["last", "name"], ["family", "name"], ["surname"]):
            for given in (["first", "name"], ["given", "name"]):
                if family in names and given in names:
                    return [names.index(given), names.index(family)]
    return []


def project(question, trace):
    if not trace.get("succeeded") or "projection" in trace:
        return trace
    checked = verify(question, trace)
    if checked is not trace:
        return checked
    answer = trace["answer"]
    columns, rows = answer["columns"], answer["rows"]
    if len(columns) < 2 or not rows or not all(isinstance(c, str) for c in columns):
        return trace
    match = REQUEST.fullmatch(" ".join(question.split()))
    if not match:
        return trace
    names = [words(c) for c in columns]
    if len(set(map(tuple, names))) < len(names):
        return trace
    keep = field_indexes(match["field"], names)
    if not keep:
        return trace
    rest = match["rest"]
    extra = ADDITION.search(rest)
    if extra:
        indexes = field_indexes(extra["field"], names)
        if not indexes or set(indexes) & set(keep):
            return trace
        keep += indexes
        rest = rest[:extra.start()]
    if len(keep) == len(columns) or re.search(
        r"\b(?:including|include|also|with|plus|show|alongside|as well|together|"
        r"both|and (?:the|its|their|his|her))\b", rest, re.I
    ):
        return trace
    subject = match["subject"].casefold()
    for i, name in enumerate(names):
        if i in keep:
            continue
        # An exact subject label in a single-field request is an auxiliary column.
        if name == [subject, "name"] and not re.search(r"\b(?:name|and|or)\b", rest, re.I):
            if trace.get("steps") and question.lower().strip().startswith("what is "):
                # Only the evidence-checked path above may drop such a display name.
                return trace
            continue
        # Require positive evidence that the entire column repeats a filter phrase.
        if name[-1:] == ["description"] and not re.search(r"\bdescription\b", rest, re.I):
            values = {" ".join(words(str(row[i]))) for row in rows}
            if len(values) == 1:
                value = values.pop()
                phrase = " " + " ".join(words(rest)) + " "
                if "," in rest and all("," in str(row[i]) for row in rows):
                    # "a, b and c" and "a, b, c" can denote the same ordered list.
                    phrase = phrase.replace(" and ", " ")
                    value = value.replace(" and ", " ")
                if len(value.split()) >= 2 and f" {value} " in phrase:
                    continue
        return trace
    return {
        **trace,
        "answer": {"columns": [columns[i] for i in keep],
                   "rows": [[row[i] for i in keep] for row in rows]},
        "projection": {"original_columns": columns, "kept_indexes": keep},
    }
