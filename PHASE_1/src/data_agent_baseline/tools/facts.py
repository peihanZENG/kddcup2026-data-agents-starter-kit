"""Evidence-backed attributes. Keep line-level observations separate from entity summaries."""
from __future__ import annotations

import re
from collections import defaultdict

from data_agent_baseline.tools.evidence import REVISION

NUMERIC = {"height_cm", "weight_kg", "amount", "creatinine", "birth_year"}
NUMBER = r"(?<![\w.])(\d+(?:\.\d+)?)"
CUES = {
    "height_cm": NUMBER + r"\s*(?:cm|centimet(?:er|re)s?)\b",
    "weight_kg": NUMBER + r"\s*(?:kg|kilograms?)\b",
    "publisher_id": r"\bpublisher(?:\s+affiliation)?(?:\s+(?:is|was|corrected|now|logged|under|with|"
                    r"recorded|the|code|as|confirmed|to|at|listed|of|designated|id|number))*\s+(\d+)\b",
    "amount": r"\b(?:amount|allocated|allocation|budget(?:ed)?)\s+"
              r"(?:(?:is|was|of|at|to|a|total|set|modest|for|initial)\s+)*\$?" + NUMBER,
    "birth_year": r"\b(?:born|birthday|birthdate|birth)\b[^.;\n]{0,92}?\b((?:18|19|20)\d{2})\b",
}
LINE_END = re.compile(r"(?<!\d)\.\s+|(?<=\d)\.(?=\s+[A-Z])|[!?]\s+")
EXTERNAL_KEY = re.compile(r"\b([A-Za-z][A-Za-z0-9]*_id)\s*[:#=]?\s*(\d+)\b", re.I)


def select_value(values, text):
    unique = list(dict.fromkeys(values))
    if len(unique) == 1:
        return unique[0]
    if unique and (REVISION.search(text) or re.search(
        r"ultimately|confirmed|withdrawn|after review|determined|remains|decision|overturned",
        text, re.I
    )):
        return values[-1]
    return None


def attributes(row):
    """Candidate values per passage. Never interpret a missing measurement as zero."""
    text = row.passage.replace("*", "")
    if not row.entity_id:
        return {}
    result = {}
    for field, pattern in CUES.items():
        # Do not substitute narrative estimates for explicitly missing registry values.
        if field in {"height_cm", "weight_kg"} and re.search(
            r"\b(?:placeholder|not available|NaN|unrecorded)\b", text, re.I
        ):
            metric = field.split("_")[0]
            if re.search(rf"\b{metric}\b[^.;]{{0,50}}\b(?:NaN|not available|0\.0)\b", text, re.I):
                continue
            if re.search(rf"\bplaceholder\b[^.;]{{0,65}}\b{metric}\b",
                         re.sub(r"(?<=\d)\.(?=\d)", "_", text), re.I):
                continue
        values = re.findall(pattern, text, flags=re.I)
        if values:
            result[field] = select_value(values, text)
    foreign = defaultdict(list)
    for name, value in EXTERNAL_KEY.findall(text):
        if value != row.entity_id:
            foreign[name.lower()].append(value)
    if len(foreign) == 1:
        result["foreign_id"] = select_value(next(iter(foreign.values())), text)
    if row.linked_id and row.linked_id.startswith("rec") and re.search(
        r"\bevent(?:_status)?\b", text, re.I
    ):
        result["event_id"] = row.linked_id

    measurements = []
    for sentence in LINE_END.split(text):
        match = re.search(r"\b(?:creatinine|CRE)\b", sentence, re.I)
        if match:
            tail = sentence[match.end():]
            tail = re.split(r"\b(?:uric acid|urea|glucose|cholesterol)\b", tail, flags=re.I)[0]
            measurements.extend(re.findall(NUMBER + r"\s*mg/dL\b", tail, flags=re.I))
    result["creatinine"] = select_value(measurements, text)

    if re.search(r"carcinogen|classification|risk profile", text, re.I):
        labels = []
        for hit in re.finditer(
            r"\b(?:non[- ]?carcinogenic|not carcinogenic|negative carcinogenic|"
            r"carcinogenic|(?:corrected to|status to|classification of|classification as) "
            r"(?:positive|negative)|(?:positive|negative) classification for carcinogenicity)\b",
            text, re.I
        ):
            label = hit[0].lower()
            labels.append("-" if label.startswith(("non", "not")) or "negative" in label else "+")
        result["label"] = select_value(labels, text)
    if re.search(r"\b(?:format|ruleset|sanctioned|sanctioning|standing|legality|ruling|"
                 r"competitive status|operational status|play environment)\b",
                 text, re.I):
        statuses = [m[0] for m in re.finditer(r"\b(Legal|Banned|Restricted|Suspended)\b", text)
                    if not re.search(r"(?:propos\w*|potential|discussions?|consider\w*)[^.]{0,45}$",
                                     text[:m.start()], re.I)]
        result["status"] = select_value(statuses, text)
        if not statuses and re.search(r"\bunrestricted (?:play|standing)\b", text, re.I):
            result["status"] = "Unrestricted"
        formats = re.findall(r"\b([A-Z][a-zA-Z]+)\s+(?:format|ruleset|environment|events|ecosystem|play|decks)\b", text)
        formats += re.findall(r"\bformat (?:known as |of )?([A-Z][a-zA-Z]+)\b", text)
        result["format"] = select_value(formats, text)
    if (row.entity_id.startswith("rec") and "event_status" not in text
            and re.search(r"\bfund|budget|allocat|categor|promot|financial|expenditur", text, re.I)):
        values = re.findall(
            r"\b(?:classified as|classified under|category of|updated to|listed as|"
            r"designated for|categorized as|categorized within the portfolio as|corrected to|"
            r"formal status to|classified within)\s+['\"]?([A-Z][a-z]+(?: [A-Z][a-z]+)?)\b",
            text,
        )
        result["category"] = select_value(values, text)
    return {k: v for k, v in result.items() if v is not None}


def extract(rows):
    facts = []
    grouped = defaultdict(lambda: defaultdict(set))
    for row in rows:
        if row.entity_id is None:
            continue
        fields = grouped[(row.source, row.entity_id)]
        for key, value in attributes(row).items():
            facts.append((row.source, row.entity_id, row.line_no, key, value,
                          bool(REVISION.search(row.passage))))
            fields[key].add(value)
    records = []
    for (source, key), fields in grouped.items():
        item = {"source": source, "entity_id": key}
        for name, values in fields.items():
            if len(values) == 1:
                value = next(iter(values))
                item[name] = float(value) if name in NUMERIC else value
        records.append(item)
    return facts, records


def register_facts(conn, rows):
    import pyarrow as pa

    facts, records = extract(rows)
    schema = pa.schema([
        ("source", pa.string()), ("entity_id", pa.string()), ("line_no", pa.int64()),
        ("attribute", pa.string()), ("value", pa.string()), ("revision_cue", pa.bool_()),
    ])
    conn.register("doc_facts", pa.Table.from_pylist(
        [dict(zip(schema.names, item)) for item in facts], schema=schema,
    ))
    fields = sorted({fact[3] for fact in facts})
    schema = pa.schema([("source", pa.string()), ("entity_id", pa.string())] + [
        (field, pa.float64() if field in NUMERIC else pa.string()) for field in fields
    ])
    conn.register("_attributes", pa.Table.from_pylist(records, schema=schema))
    conn.execute("""
        CREATE TEMP VIEW doc_records AS
        SELECT a.entity_id AS id, a.*, e.passage
        FROM _attributes a JOIN doc_entities e USING(source, entity_id)
    """)
