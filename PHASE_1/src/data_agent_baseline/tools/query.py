"""One statement over this task's files. No persistent database or extension downloads."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import Timer

from data_agent_baseline.tools.catalog import DATABASES, files, sample, tables
from data_agent_baseline.tools.evidence import documents, register_documents, evidence_hint


def sources(task):
    names = DOCUMENT_TABLES.copy() if any(documents(task)) else set()
    for relative, path in files(task):
        try:
            if path.suffix.lower() in DATABASES:
                entries = list(tables(path))
            elif path.suffix.lower() in {".csv", ".json"}:
                entries = [(path.stem, None)]
            else:
                continue
        except sqlite3.Error:
            continue
        for table, fields in entries:
            base = re.sub(r"\W", "_", table) or "data"
            name = base
            suffix = 1
            while name.lower() in names:
                suffix += 1
                name = f"{base}_{suffix}"
            names.add(name.lower())
            yield name, relative, path, table, fields


DOCUMENT_TABLES = {"doc_lines", "doc_entities", "doc_records", "doc_facts", "_attributes"}


def document_aliases(task):
    used = DOCUMENT_TABLES | {name.lower() for name, *_ in sources(task)}
    result = {}
    for source, path in documents(task):
        alias = re.sub(r"\W", "_", path.stem)
        while not alias or alias.lower() in used or alias[0].isdigit():
            alias = "doc_" + alias
        used.add(alias.lower())
        result[source] = alias
    return result


def relations(task):
    pairs = [f'{name}={rel}' + (f"/{table}" if fields else "")
             for name, rel, _, table, fields in sources(task)]
    if not pairs:
        return ""
    return "\nFull tables in query_data (DuckDB): " + ", ".join(pairs)[:1500]


def schema_fields(task):
    import csv

    schemas = {}
    for name, _, path, _, fields in sources(task):
        try:
            schemas[name] = [c for c, _ in fields] if fields else list(sample(path)[1])
        except (ValueError, OSError, csv.Error, StopIteration):
            continue
    return schemas


def describe_documents(task):
    return evidence_hint(task, document_aliases(task), schema_fields(task))


def quoted(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def load_sqlite(conn, name, path: Path, table, fields):
    # Read the original in batches. SQLite stores many identifiers with TEXT affinity.
    import pyarrow as pa

    def arrow_type(declared):
        kind = declared.upper()
        if "INT" in kind:
            return pa.int64()
        if any(part in kind for part in ("FLOA", "REAL", "DOUB")):
            return pa.float64()
        if "BLOB" in kind:
            return pa.binary()
        return pa.string()

    schema = pa.schema([(field, arrow_type(kind)) for field, kind in fields])
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        cursor = db.execute(f"SELECT * FROM {quoted(table)}")
        target = quoted(name)
        conn.register("_batch", schema.empty_table())
        conn.execute(f"CREATE TEMP TABLE {target} AS SELECT * FROM _batch")
        while rows := cursor.fetchmany(8192):
            arrays = []
            for field, values in zip(schema, zip(*rows)):
                if pa.types.is_string(field.type):
                    values = [None if v is None else str(v) for v in values]
                arrays.append(pa.array(values, type=field.type))
            conn.register("_batch", pa.Table.from_arrays(arrays, schema=schema))
            conn.execute(f"INSERT INTO {target} SELECT * FROM _batch")
        conn.unregister("_batch")


def query_data(task, sql: str, limit: int = 50, *, budget_seconds=None):
    import duckdb

    if not 1 <= limit <= 500:
        raise ValueError("limit must be 1..500")
    identifiers = {word.lower() for word in re.findall(r"\w+", sql)}
    selected = [s for s in sources(task) if s[0].lower() in identifiers]
    with duckdb.connect(config={"threads": 2}) as conn:
        # Match SQLite division by zero. Undefined unit prices must not pass lower bounds.
        conn.execute("SET ieee_floating_point_ops=false")
        conn.execute("SET allowed_paths=?", [[p.as_posix() for _, _, p, _, f in selected if f is None]])
        conn.execute("SET enable_external_access=false")
        conn.execute("SET lock_configuration=true")
        statements = conn.extract_statements(sql)
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise ValueError("Expected one SELECT or WITH ... SELECT over task tables")
        for name, _, path, table, fields in selected:
            if fields is not None:
                load_sqlite(conn, name, path, table, fields)
            elif path.suffix.lower() == ".csv":
                conn.read_csv(path.as_posix(), all_varchar=True, header=True).create_view(name)
            else:
                relation = conn.read_json(
                    path.as_posix(), sample_size=-1,
                    maximum_object_size=max(16777216, path.stat().st_size + 1024),
                )
                if sample(path)[0] == "JSON.records[]":
                    relation = relation.project("unnest(records, recursive := true)")
                relation.create_view(name)
        aliases = document_aliases(task) if any(documents(task)) else {}
        if aliases and (DOCUMENT_TABLES | {a.lower() for a in aliases.values()}) & identifiers:
            from data_agent_baseline.tools.facts import register_facts

            register_facts(conn, register_documents(conn, task))
            for source, alias in aliases.items():
                literal = source.replace("'", "''")
                conn.execute(f"CREATE TEMP VIEW {quoted(alias)} AS "
                             f"SELECT * FROM doc_records WHERE source='{literal}'")
        timer = Timer(budget_seconds, conn.interrupt) if budget_seconds else None
        if timer:
            timer.start()
        try:
            cursor = conn.execute(sql)
        except duckdb.BinderException as exc:
            if "column" not in str(exc).lower():
                raise
            # Only use registered relation names, never interpolate SQL from a diagnostic.
            candidates = [s[0] for s in selected]
            if aliases:
                candidates = [n for n in [*aliases.values(), *sorted(DOCUMENT_TABLES)]
                              if n.lower() in identifiers] + candidates
            schemas = []
            for relation in candidates[:6]:
                try:
                    fields = conn.table(relation).columns
                except duckdb.Error:
                    continue
                schemas.append(f"{relation}({', '.join(fields)[:230]})")
            if not schemas:
                raise
            raise ValueError(str(exc).splitlines()[0] + "\nBound schema: " +
                             " | ".join(schemas)[:700] +
                             ". Repair the referenced field on its own relation.") from exc
        finally:
            if timer:
                timer.cancel()
                timer.join()
        columns = [item[0] for item in cursor.description]
        rows = cursor.fetchmany(limit + 1)
        return {
            "columns": columns,
            "rows": json.loads(json.dumps(rows[:limit], default=str)),
            "row_count": min(len(rows), limit),
            "truncated": len(rows) > limit,
        }
