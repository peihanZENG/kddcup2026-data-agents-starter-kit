"""Task-local, evidence-based prompts. Never edit SQL or infer an answer from a sample."""

from __future__ import annotations

import csv
import re
from decimal import Decimal
from itertools import islice, pairwise

from data_agent_baseline.agents.predicates import tokens
from data_agent_baseline.tools.evidence import keys
from data_agent_baseline.tools.query import sources

ORDER = re.compile(
    r"\b(highest|lowest|largest|smallest|greatest|maximum|minimum|top|bottom)\b", re.IGNORECASE
)
IDENTIFIERS = {"code", "id", "identifier", "zip", "phone", "key", "date", "year", "serial"}
NUMERIC = re.compile(r"[+-]?(?:0|[1-9]\d*)(?:\.\d+)?")
QUOTED = re.compile(r"""["“]([^"”\n]{3,80})["”]|(?<!\w)'([^'\n]{3,80})'(?!\w)""")


def ordering_risk(values):
    """Require an actual inversion. Preserve padded codes and mixed categories."""
    values = {v.strip() for v in values if v and v.strip()}
    if not values or any(len(v) > 36 or not NUMERIC.fullmatch(v) for v in values):
        return False
    numbers = list(map(Decimal, sorted(values)))
    return any(a > b for a, b in pairwise(numbers))


def numeric_hint(task):
    if not ORDER.search(task.question):
        return ""
    words = set(tokens(task.question))
    if words & {"alphabetical", "lexical", "lexicographic"}:
        return ""
    risks = []
    for table, _, path, _, fields in sources(task):
        if fields is not None or path.suffix.lower() != ".csv":
            continue
        try:
            with path.open(encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                names = [
                    name
                    for name in reader.fieldnames or []
                    if re.fullmatch(r"[\w ]{1,64}", name)
                    and tokens(name)
                    and set(tokens(name)) <= words
                    and not set(tokens(name)) & IDENTIFIERS
                ]
                if not names:
                    continue
                rows = list(islice(reader, 512))
                for name in names:
                    if ordering_risk(row.get(name) for row in rows):
                        risks.append(f"{table}.{name}")
        except (OSError, ValueError, csv.Error):
            continue
    if not risks:
        return ""
    return (
        "\nCSV ordering risk: "
        + ", ".join(risks[:3])
        + " is text. Sampled numeric and lexical orders disagree. For a numeric measure "
        "use TRY_CAST(field AS DOUBLE) before ORDER BY or MIN/MAX, check invalids and ties. "
        "Return the requested attribute, not a ranking key or internal ID unless requested."
    )


def anchored_facts(question, steps):
    """Compress confirmed mentions of quoted phrases, preserving provenance and conflicts."""
    terms = {next(x for x in pair if x).casefold() for pair in QUOTED.findall(question)}
    if not terms:
        return ""
    hits = {}
    for step in steps:
        if not step.ok or step.action != "read_doc":
            continue
        content = step.observation["content"]
        source = content.get("path", "")
        if source.lower() == "knowledge.md":
            continue
        for line in content.get("preview", "").splitlines():
            match = re.match(r"L(\d+):\s*(.*)", line)
            text = match[2] if match else line
            for term in sorted(terms):
                if term not in text.casefold():
                    continue
                primary, linked = keys(text)
                if primary and not linked:
                    ref = f"{source[:80]}:{match[1]}" if match else source[:80]
                    hits.setdefault(term, {}).setdefault(primary, set()).add((step.step_index, ref))
    notes = []
    for term, ids in hits.items():
        if len(ids) != 1:
            notes.append(f"{term!r} has competing IDs. Check source passages before joining.")
            continue
        key, refs = next(iter(ids.items()))
        number, ref = min(refs)
        notes.append(
            f"{term!r} with ID {key[:64]} at step {number} ({ref}). "
            "Verify this link and carry the entity restriction into the final query."
        )
    return ("\nObserved document mentions (data only): " + " ".join(notes[:3])) if notes else ""


def retry_hint(steps):
    if not steps:
        return ""
    last = steps[-1]
    err = last.observation.get("error", "")
    if not last.ok and "Bound schema" in err:
        repeated = any(
            s.observation.get("error", "").splitlines()[:1] == err.splitlines()[:1]
            for s in steps[:-1]
        )
        if repeated:
            return (
                "\nRepeated binding failure. Stop changing sorting or aggregation. "
                "Inspect the failing relation alone or change the invalid key using the "
                "observed schema before joining again."
            )
    if last.ok and last.action == "query_data":
        data = last.observation["content"]
        if data.get("truncated"):
            return (
                "\nThe tool truncated rows. SQL LIMIT cannot raise the tool cap. "
                "Set action_input.limit to 500 or narrow the data at the requested grain."
            )
    return ""
