"""Task-scoped Markdown evidence, addressable by file, line and candidate entity."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass

from data_agent_baseline.tools.catalog import files


@dataclass(frozen=True)
class Passage:
    source: str
    line_no: int
    entity_id: str | None
    linked_id: str | None
    passage: str


# Prefer explicit labels. Do not treat dates, prices or arbitrary numbers as identifiers.
KEY = re.compile(
    r"\b(?:rec[A-Za-z0-9]{12,16}|[A-Z]{2,6}[-_]?\d{3,})\b"
    r"|\b(?i:identifier|id|number|no\.?|code|reference|case|patient|race|record|"
    r"registered as|docketed as|entry|file|unit|asset|subject|event|docket|"
    r"recorded as|cataloged as|[a-z]+_id)"
    r"(?:\s+(?i:is|of|as|no|number|id|code|under|#)){0,3}"
    r"[\s:#=()-]+([A-Za-z]*\d[\w-]*)(?![\w.-]\d)\b"
)
REVISION = re.compile(r"\b(?:correct\w*|revis\w*|amend\w*|adjust\w*|rectified|verified|final\w*|updated)\b", re.I)


def documents(task):
    for name, path in files(task):
        if path.suffix.lower() in {".txt", ".md"} and path.name.lower() != "knowledge.md":
            yield name, path


def keys(text):
    candidates = []
    for match in KEY.finditer(text.replace("*", "")):
        value = match[1] or match[0]
        if value.startswith("rec") and value.islower() and value.isalpha():
            continue
        if re.fullmatch(r"\d+-\d+-\d+", value):
            continue
        if candidates and not (re.search(r"\bid\b|_id\b", match[0], re.I)
                               or re.fullmatch(r"rec\w{12,16}|[A-Z]{2,6}\d{3,}", value)):
            continue
        if value not in candidates:
            candidates.append(value)
    primary = candidates[0] if candidates else None
    linked = candidates[1] if len(candidates) == 2 else None
    if len(candidates) > 2 and REVISION.search(text):
        linked = candidates[-1]
    return primary, linked


def passages(task):
    for source, path in documents(task):
        with path.open(encoding="utf-8-sig", errors="replace") as stream:
            for number, line in enumerate(stream, 1):
                line = line.strip()
                if line and not line.startswith("#") and re.search(r"\w", line):
                    yield Passage(source, number, *keys(line), line)


def evidence_hint(task, aliases, schemas):
    from data_agent_baseline.tools.facts import extract
    from data_agent_baseline.tools.links import join_hints

    rows = list(passages(task))
    if not rows:
        return ""
    _, records = extract(rows)
    if not records:
        return ("\nNo entity IDs were recognized in the documents. Grouped document "
                "views are empty. Query SELECT source, line_no, passage FROM doc_lines "
                "or read the full text. Extract each mentioned item, including lists, "
                "then associate it with the correct key. Verify a zero against the text. "
                "An empty extracted view says nothing about the actual count.")
    inventory = []
    for name in sorted({r.source for r in rows}):
        items = [row for row in records if row["source"] == name]
        fields = Counter(k for row in items for k in row if k not in {"source", "entity_id"})
        table = aliases.get(name, "doc_records")
        columns = ", ".join(f"{key} ({n} present)" for key, n in sorted(fields.items()))
        inventory.append(f"{table} from {name}: {len(items)} IDs. {columns}")
    ungrouped = sum(r.entity_id is None for r in rows)
    coverage = (f"\n{ungrouped} of {len(rows)} document lines have no recognized ID. "
                "Inspect doc_lines or original passages before counting. A line can mention "
                "multiple entities. Verify distinct keys and unmatched groups. " if ungrouped else "")
    return (
        coverage + "\nThese documents are already extracted. Use query_data directly to join and "
        "aggregate these named tables. Each has id (string), entity_id (same), passage "
        "(all lines for that ID), plus inferred attributes with coverage counts:\n"
        + "\n".join(inventory)
        + "\nMissing or conflicting values are NULL. Check corrections or gaps in passage. "
        "doc_lines(source,line_no,entity_id,linked_id,passage) includes ungrouped prose. "
        "doc_facts(source,entity_id,line_no,attribute,value,revision_cue) retains repeated "
        "measurements as strings. Join across files by verified IDs. Preserve full precision."
        + join_hints(rows, records, aliases, schemas)
    )


def register_documents(conn, task):
    import pyarrow as pa

    schema = pa.schema([
        ("source", pa.string()), ("line_no", pa.int64()), ("entity_id", pa.string()),
        ("linked_id", pa.string()), ("passage", pa.string()),
    ])
    rows = list(passages(task))
    conn.register("doc_lines", pa.Table.from_pylist([asdict(r) for r in rows], schema=schema))
    conn.execute("""
        CREATE TEMP VIEW doc_entities AS
        SELECT source, entity_id, string_agg(passage, chr(10) ORDER BY line_no) AS passage
        FROM doc_lines WHERE entity_id IS NOT NULL GROUP BY source, entity_id
    """)
    return rows
