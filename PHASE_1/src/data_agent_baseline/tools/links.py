"""Derive candidate joins from observed entity overlap and available schemas."""
from collections import Counter, defaultdict
from itertools import combinations
import re

from data_agent_baseline.tools.facts import EXTERNAL_KEY


def normalize(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def join_hints(rows, records, aliases, schemas):
    by_file = defaultdict(set)
    attributes = defaultdict(set)
    for row in records:
        source = row["source"]
        by_file[source].add(row["entity_id"])
        attributes[source].update(row.keys() - {"entity_id", "source"})
    hints = []
    for a, b in combinations(sorted(by_file), 2):
        overlap = len(by_file[a] & by_file[b])
        # Overlap is a retrieval signal only. Two unrelated files may have similar IDs.
        if overlap >= 3 and overlap * 2 >= min(len(by_file[a]), len(by_file[b])):
            hints.append(f"{aliases[a]}.entity_id = {aliases[b]}.entity_id "
                         f"({overlap} shared IDs; verify these refer to the same subjects)")
    external = defaultdict(Counter)
    for row in rows:
        for field, _ in EXTERNAL_KEY.findall(row.passage):
            external[row.source][field.lower()] += 1
    for source, fields in attributes.items():
        for field in sorted(fields):
            if not field.endswith("_id"):
                continue
            original = field
            if field == "foreign_id":
                if len(external[source]) != 1:
                    continue
                original = next(iter(external[source]))
            target = normalize(original[:-3])
            for name, columns in schemas.items():
                if normalize(name).removesuffix("s") != target.removesuffix("s"):
                    continue
                for column in columns:
                    if normalize(column) in {"id", normalize(original)}:
                        hints.append(f'{aliases[source]}.{field} = {name}."{column}"')
                        break
    if not hints:
        return ""
    return ("\nCandidate joins to check with query_data: " + "; ".join(hints[:8]) +
            ". Use the fields from their own sources. Check unmatched keys and join multiplicity.")
