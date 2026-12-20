"""Offline diagnostics. Run only after inference, from PHASE_1."""
import argparse
import csv
import json
import math
import re
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext
from pathlib import Path
from statistics import median

DEV = [f"task_{i}" for i in (11, 19, 169, 269, 350, 418)]
DOCUMENTS = [f"task_{i}" for i in (344, 352, 379, 396, 418, 420)]
PANELS = {
    "confirm": [f"task_{i}" for i in (38, 200, 379, 420, 180, 199, 352)],
    "residual": [f"task_{i}" for i in (163, 169, 173, 180, 199, 269, 344, 352, 418, 80, 379, 420)],
    "scope": [f"task_{i}" for i in (25, 64, 86, 163, 199, 19, 80, 243)],
    "rescue": DOCUMENTS,
    "intent": [f"task_{i}" for i in (19, 64, 80, 86, 89, 163, 196, 199, 243, 259, 194, 249)],
    "long": [f"task_{i}" for i in (22, 38, 180, 199, 214, 418)],
    "prose": [f"task_{i}" for i in (330, 344, 349, 350, 352, 355, 379, 396, 408, 415, 418, 420)],
    "semantic": [f"task_{i}" for i in (19, 25, 38, 75, 86, 173, 194, 199, 243, 249, 269, 303)],
}
QUERIES = {"execute_python", "execute_context_sql", "query_data"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(map(tuple, csv.reader(handle, strict=True)))
    if not rows or not rows[0] or any(len(r) != len(rows[0]) for r in rows):
        raise ValueError(f"Invalid CSV: {path}")
    return rows


def normalized(value):
    """Local approximation of the published cell normalization, independent of headers."""
    raw = value.replace("\r", "").replace("\n", "").strip()
    if raw.casefold() in {"", "null", "none", "nan", "nat", "<na>"}:
        return ""
    if re.fullmatch(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", raw):
        try:
            with localcontext() as ctx:
                number = Decimal(raw)
                if number.adjusted() > 1000:
                    return raw
                ctx.prec = max(28, number.adjusted() + 5)
                rounded = number.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
                return str(rounded) if rounded else "0.00"
        except DecimalException:
            return raw
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})([T ].+)?", raw)
    if match:
        try:
            day = date(*map(int, match.groups()[:3])).isoformat()
            if not match[4]:
                return day
            dt = datetime.fromisoformat(day + match[4].replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            return dt.isoformat()
        except (OverflowError, ValueError):
            pass
    return raw


def column_metrics(prediction, gold):
    """Count each normalized column once per occurrence, including duplicate values."""
    def signatures(table_rows):
        return Counter(tuple(sorted(map(normalized, column)))
                       for column in zip(*table_rows[1:]))

    predicted = len(prediction[0]) if prediction else 0
    expected = len(gold[0])
    matched = sum((signatures(prediction) & signatures(gold)).values())
    return {
        "columns_full": matched == expected == predicted and len(prediction) > 1,
        "columns_matched": matched, "columns_gold": expected, "columns_predicted": predicted,
        "column_recall": matched / expected,
        "extra_fraction": (predicted - matched) / predicted if predicted else 0.0,
    }


def compare(prediction, gold):
    same_width = bool(prediction) and len(prediction[0]) == len(gold[0])
    same_bag = same_width and Counter(prediction[1:]) == Counter(gold[1:])
    return {
        "nonempty": len(prediction) > 1,
        **column_metrics(prediction, gold),
        "exact": prediction == gold,
        "unordered": same_bag and prediction[0] == gold[0],
        "values": same_width and prediction[1:] == gold[1:],
        "unordered_values": same_bag,
        "header": bool(prediction) and prediction[0] == gold[0],
        "row_count": len(prediction) == len(gold),
    }


def analyze(task, run, dataset):
    folder = run / task
    trace = read_json(folder / "trace.json")
    if trace["task_id"] != task:
        raise ValueError(f"Wrong trace for {task}")
    steps = trace["steps"]
    usage = trace.get("usage", [])
    gold = table(dataset / "output" / task / "gold.csv")
    prediction = []
    if trace["succeeded"]:
        try:
            prediction = table(folder / "prediction.csv")
        except (OSError, csv.Error, ValueError):
            pass
    timing = folder / "timing.json"
    failure = trace.get("failure_reason") or ""
    status = "submitted" if prediction else "invalid"
    if failure:
        status = ("missing_evidence" if failure.startswith("Missing evidence:") else
                  "step_limit" if "max_steps" in failure else
                  "timeout" if "timed out" in failure else
                  "model_error" if "Model request" in failure else "other_error")

    automatic = sum(bool(s["observation"].get("programmatic")) for s in steps)

    def total(key):
        extra = trace.get("verification", {}).get("calls", 0)
        if usage and len(usage) == len(steps) - automatic + extra and all(u.get(key) is not None for u in usage):
            return sum(u[key] for u in usage)
        return None

    actions = [(s["action"], json.dumps(s["action_input"], sort_keys=True))
               for s in steps if s["action"] != "__error__"]
    return {
        "task": task,
        "level": read_json(dataset / "input" / task / "task.json")["difficulty"],
        "status": status,
        "valid": bool(prediction),
        **compare(prediction, gold),
        "wall": read_json(timing)["wall_seconds"] if timing.exists() else None,
        "internal": trace["e2e_elapsed_seconds"],
        "steps": len(steps),
        "programmatic": automatic,
        "reviews": sum(s["action"] == "review_answer" for s in steps),
        "precision_restored": sum(bool(s["observation"].get("precision_restored"))
                                  for s in steps),
        "errors": sum(not s["ok"] for s in steps),
        "repeated": len(actions) - len(set(actions)),
        "wrong_table": sum("no such table" in str(s["observation"]).lower()
                           for s in steps if not s["ok"]),
        "wrong_file": sum("file is not a database" in str(s["observation"]).lower()
                          for s in steps if not s["ok"]),
        "parse_errors": sum(s["action"] == "__error__" and "line " in
                            s["observation"].get("error", "") for s in steps),
        "before_query": next((i for i, s in enumerate(steps)
                              if s["ok"] and s["action"] in QUERIES), None),
        **{key: total(key) for key in ("prompt_tokens", "completion_tokens", "retries")},
    }


def summarize(rows):
    result = {"n": len(rows), "status": dict(Counter(r["status"] for r in rows))}
    for key in ("column_recall", "extra_fraction"):
        result["mean_" + key] = round(sum(r[key] for r in rows) / len(rows), 6)
    for key in ("valid", "nonempty", "exact", "unordered", "values", "unordered_values",
                "columns_full", "columns_matched", "columns_gold", "columns_predicted",
                "header", "row_count", "steps",
                "errors", "repeated", "wrong_table", "wrong_file", "parse_errors",
                "reviews", "precision_restored", "programmatic",
                "prompt_tokens", "completion_tokens",
                "retries", "before_query", "wall", "internal"):
        values = sorted(r[key] for r in rows if r[key] is not None)
        result[key] = round(sum(values), 3) if values else None
        if len(values) != len(rows):
            result[key + "_missing"] = len(rows) - len(values)
        if key in {"wall", "internal", "before_query"} and values:
            result[key + "_median"] = round(median(values), 3)
            result[key + "_p95"] = values[math.ceil(.95 * len(values)) - 1]
    return result


def report(run, dataset, tasks):
    rows = [analyze(task, run, dataset) for task in tasks]
    if not rows:
        raise ValueError("No tasks selected")
    return {
        "run": run.name,
        "summary": summarize(rows),
        "levels": {level: summarize([r for r in rows if r["level"] == level])
                   for level in sorted({r["level"] for r in rows})},
        "tasks": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--against", type=Path)
    parser.add_argument("--dataset", type=Path, default=Path("data/public"))
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--dev", action="store_true")
    selection.add_argument("--documents", action="store_true")
    selection.add_argument("--panel", choices=PANELS)
    selection.add_argument("--remaining", action="store_true",
                           help="Exclude both phase-two development panels")
    args = parser.parse_args()
    tasks = DEV if args.dev else sorted(
        (p.name for p in (args.dataset / "input").glob("task_*") if p.is_dir()),
        key=lambda name: int(name[5:]),
    )
    if args.documents:
        tasks = DOCUMENTS
    if args.panel:
        tasks = PANELS[args.panel]
    if args.remaining:
        selected = set(PANELS["prose"]) | set(PANELS["semantic"])
        tasks = [task for task in tasks if task not in selected]
    data = report(args.run, args.dataset, tasks)
    if args.against:
        other = report(args.against, args.dataset, tasks)
        data["against"] = other["run"]
        for key in ("columns_full", "exact", "values", "valid"):
            for label, wanted in [("gained", True), ("lost", False)]:
                data[key + "_" + label] = [
                    a["task"] for a, b in zip(data["tasks"], other["tasks"])
                    if a[key] == wanted and b[key] != wanted
                ]
    path = args.run / ("dev.json" if args.dev else "evaluation.json")
    if args.documents:
        path = args.run / "documents.json"
    if args.panel:
        path = args.run / (args.panel + ".json")
    if args.remaining:
        path = args.run / "remaining.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in data.items() if k not in {"tasks", "levels"}}))


if __name__ == "__main__":
    main()
