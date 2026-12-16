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
    r"\b(?:rec[A-Za-z0-9]{14}|[A-Z]{2,6}[-_]?\d{3,})\b"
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
        if re.fullmatch(r"\d+-\d+-\d+", value):
            continue
        if candidates and not re.search(r"\bid\b|_id|^rec|^[A-Z]{2,6}\d", match[0], re.I):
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


def evidence_hint(task):
    rows = list(passages(task))
    if not rows:
        return ""
    counts = Counter(r.source for r in rows)
    ids = {(r.source, r.entity_id) for r in rows if r.entity_id}
    inventory = ", ".join(
        f"{name}: {n} lines, {sum(s == name for s, _ in ids)} candidate IDs"
        for name, n in counts.items()
    )
    return (
        "\nFor documents use query_data: doc_lines(source,line_no,entity_id,linked_id,passage) "
        "includes all prose, doc_entities(source,entity_id,passage) groups evidence from "
        "multiple lines for each ID in one file. String IDs are inferred, linked_id is a "
        "candidate second identifier. Check conflicting statements against corrections. "
        "Use these tables directly for filtering and joins. " + inventory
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
