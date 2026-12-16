from __future__ import annotations

import csv
from itertools import islice
from pathlib import Path

from data_agent_baseline.benchmark.schema import PublicTask


def resolve_context_path(task: PublicTask, relative_path: str) -> Path:
    candidate = (task.context_dir / relative_path).resolve()
    context_root = task.context_dir.resolve()
    if context_root not in candidate.parents and candidate != context_root:
        raise ValueError(f"Path escapes context dir: {relative_path}")
    if not candidate.exists():
        raise FileNotFoundError(f"Missing context asset: {relative_path}")
    return candidate


def list_context_tree(task: PublicTask, *, max_depth: int = 4) -> dict[str, object]:
    entries: list[dict[str, object]] = []

    def walk(path: Path, depth: int) -> None:
        if depth > max_depth:
            return
        for child in sorted(path.iterdir(), key=lambda item: (item.is_file(), item.name)):
            rel_path = child.relative_to(task.context_dir).as_posix()
            entries.append(
                {
                    "path": rel_path,
                    "kind": "dir" if child.is_dir() else "file",
                    "size": child.stat().st_size if child.is_file() else None,
                }
            )
            if child.is_dir():
                walk(child, depth + 1)

    walk(task.context_dir, 1)
    return {
        "root": ".",
        "entries": entries,
    }


def read_csv_preview(task: PublicTask, relative_path: str, *, max_rows: int = 20) -> dict[str, object]:
    path = resolve_context_path(task, relative_path)
    limit = max(1, min(max_rows, 20))
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        data_rows = list(islice(reader, limit + 1))
    return {
        "path": relative_path,
        "columns": header,
        "rows": data_rows[:limit],
        "row_count": min(limit, len(data_rows)),
        "truncated": len(data_rows) > limit,
    }


def read_json_preview(task: PublicTask, relative_path: str, *, max_chars: int = 4000) -> dict[str, object]:
    return read_doc_preview(task, relative_path, max_chars=min(2200, max_chars))


def read_doc_preview(task: PublicTask, relative_path: str, *, max_chars: int = 4000,
                     query: str = "") -> dict[str, object]:
    path = resolve_context_path(task, relative_path)
    max_chars = max(1, min(max_chars, 4000))
    with path.open(encoding="utf-8-sig", errors="replace") as handle:
        if not query.strip():
            text = handle.read(max_chars + 1)
        else:
            words = {w.strip(",.?").casefold() for w in query.split() if len(w) > 1}
            hits = []
            for number, line in enumerate(handle, 1):
                lower = line.casefold()
                positions = [lower.index(w) for w in words if w in lower]
                if positions:
                    start = max(0, min(positions) - 250)
                    hits.append((-len(positions), number, line[start:start+950].strip()))
            text = "\n".join(f"L{i}: {line}" for _, i, line in sorted(hits)[:8])
    return {
        "path": relative_path,
        "preview": text[:max_chars],
        "truncated": bool(query.strip()) or len(text) > max_chars,
    }
