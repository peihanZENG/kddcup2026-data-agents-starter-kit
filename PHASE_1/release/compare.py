"""Paired analysis of two completed runs. No API calls or output rewriting."""

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / d) for d in ("src", "experiments")]
import ablate
import checkpoints
import evaluate


def measure(root, dataset, tasks):
    manifest = checkpoints.load(root / "manifest.json")
    if sorted(manifest["tasks"]) != sorted(tasks) or not (root / "summary.json").is_file():
        raise ValueError(f"Incomplete or mismatched run {root.name}")
    rows = []
    for task in tasks:
        folder = root / task
        checkpoints.artifact(folder, task)
        row = evaluate.analyze(task, root, dataset)
        prediction = evaluate.table(folder / "prediction.csv") if row["valid"] else []
        gold = evaluate.table(dataset / "output" / task / "gold.csv")
        row["paired"] = ablate.paired(prediction, gold)
        row["unreported_calls"] = 0
        if row["status"] in {"timeout", "model_error"} and row["prompt_tokens"] is None:
            if row["wall"] is None or row["valid"]:
                raise ValueError(f"Inconsistent termination for {root.name}/{task}")
            row.update(tokens=None, unreported_calls=None)
            print(
                f"WARNING {root.name}/{task} has no final usage ledger. "
                "Keep this failed task and its elapsed time.",
                file=sys.stderr,
            )
            rows.append(row)
            continue
        if row["prompt_tokens"] is None or row["completion_tokens"] is None:
            trace = evaluate.read_json(folder / "trace.json")
            usage = trace["usage"]
            optional = trace.get("verification", {}).get("calls", 0)
            expected = len(trace["steps"]) - row["programmatic"] + optional
            if len(usage) != expected or not optional:
                raise ValueError(f"Missing model calls for {root.name}/{task}")
            keys = ("prompt_tokens", "completion_tokens")
            unknown = [i for i, u in enumerate(usage) if any(u[k] is None for k in keys)]
            if not unknown or min(unknown) < len(usage) - optional:
                raise ValueError(f"Missing primary usage for {root.name}/{task}")
            row["unreported_calls"] = len(unknown)
            for key in keys:
                row[key] = sum(u[key] for u in usage if u[key] is not None)
            print(
                f"WARNING {root.name}/{task} tokens are a lower bound, "
                f"{len(unknown)} optional calls missing usage",
                file=sys.stderr,
            )
        if any(row[k] is None for k in ("prompt_tokens", "completion_tokens", "wall", "retries")):
            raise ValueError(f"Missing cost or timing information for {root.name}/{task}")
        row["tokens"] = row["prompt_tokens"] + row["completion_tokens"]
        rows.append(row)
    summary = evaluate.summarize(rows)
    summary.update(
        unreported_calls=sum(
            r["unreported_calls"] for r in rows if r["unreported_calls"] is not None
        ),
        missing_ledgers=sum(r["tokens"] is None for r in rows),
        tokens_are_lower_bound=any(r["tokens"] is None or r["unreported_calls"] for r in rows),
        paired=sum(r["paired"] for r in rows),
        tokens=sum(r["tokens"] for r in rows if r["tokens"] is not None),
        miss_tokens=sum(
            r["tokens"] for r in rows if not r["columns_full"] and r["tokens"] is not None
        ),
        miss_seconds=round(sum(r["wall"] for r in rows if not r["columns_full"]), 3),
    )
    return {"run": root.name, "summary": summary, "tasks": rows}


def compare(control, candidate, dataset):
    tasks = sorted(
        (p.name for p in (dataset / "input").glob("task_*") if p.is_dir()),
        key=lambda name: int(name[5:]),
    )
    if not tasks:
        raise ValueError("No tasks")
    a, b = [measure(root, dataset, tasks) for root in (control, candidate)]
    changes = {}
    for metric in ("columns_full", "paired", "exact", "nonempty"):
        changes[metric] = {
            name: [
                x["task"]
                for x, y in zip(a["tasks"], b["tasks"])
                if x[metric] != y[metric] and y[metric] == value
            ]
            for name, value in (("gains", True), ("losses", False))
        }
    for metric in ("tokens", "wall", "wall_median", "wall_p95"):
        if metric == "tokens" and any(x["summary"]["tokens_are_lower_bound"] for x in (a, b)):
            changes["tokens_pct"] = None
            continue
        baseline = a["summary"][metric]
        changes[metric + "_pct"] = (
            round(100 * (b["summary"][metric] / baseline - 1), 2) if baseline else None
        )
    return {"control": a, "candidate": b, "changes": changes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "candidate", "dataset", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    data = compare(args.control, args.candidate, args.dataset)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, indent=2), encoding="utf-8")
    metrics = [
        "columns_full",
        "paired",
        "exact",
        "nonempty",
        "status",
        "tokens",
        "wall",
        "steps",
        "errors",
        "retries",
        "unreported_calls",
    ]
    with args.output.with_suffix(".csv").open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        writer.writerow(
            ["task", "level"] + [f"{k}_{s}" for k in metrics for s in ("control", "candidate")]
        )
        for a, b in zip(data["control"]["tasks"], data["candidate"]["tasks"]):
            writer.writerow([a["task"], a["level"]] + [r[k] for k in metrics for r in (a, b)])
    for key in ("control", "candidate"):
        run = data[key]
        print(
            run["run"],
            {
                k: run["summary"][k]
                for k in metrics
                + [
                    "n",
                    "wall_median",
                    "wall_p95",
                    "miss_tokens",
                    "miss_seconds",
                    "mean_column_recall",
                ]
            },
        )
    print(data["changes"])


if __name__ == "__main__":
    main()
