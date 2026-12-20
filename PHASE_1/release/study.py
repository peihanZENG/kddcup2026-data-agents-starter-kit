"""Audit matched trajectories offline. Never import this module in the task worker."""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / d) for d in ("src", "experiments")]
import ablate
import checkpoints
import evaluate

from data_agent_baseline.benchmark.dataset import DABenchPublicDataset


def cost(usage):
    return sum(
        u[k] for u in usage for k in ("prompt_tokens", "completion_tokens") if u[k] is not None
    )


def missing(usage):
    return sum(any(u[k] is None for k in ("prompt_tokens", "completion_tokens")) for u in usage)


def analyze(task, run, dataset, budget=16):
    name = task.task_id
    folder = run / name
    checkpoints.artifact(folder, name)
    trace = evaluate.read_json(folder / "trace.json")
    wall = evaluate.read_json(folder / "timing.json")["wall_seconds"]
    usage = trace["usage"]
    steps = trace["steps"]
    log = trace.get("verification", {})
    calls = log.get("calls", 0)
    base = len(usage) - calls
    if base != sum(not s["observation"].get("programmatic") for s in steps):
        raise ValueError(f"Unmatched call ledger for {name}")
    if missing(usage[:base]):
        raise ValueError(f"Missing primary usage for {name}")
    turns = sum(not s["observation"].get("programmatic") for s in steps[:budget])
    variants = dict(ablate.stages(task, trace))
    if variants["tree"]["answer"] != trace["answer"]:
        raise ValueError(f"Trace reconstruction failed for {name}")
    gold = evaluate.table(dataset / "output" / name / "gold.csv")
    row = {
        "task": name,
        "difficulty": task.difficulty if hasattr(task, "difficulty") else "",
        "turns": len(steps),
        "extra": max(0, len(steps) - budget),
        "calls": calls,
        "check_unreported": missing(usage[: base + min(calls, 1)]),
        "tree_unreported": missing(usage),
        "action": log.get("selected", "original"),
        "status": log.get("status", "no_answer" if not trace["answer"] else "off"),
        "proposal": log.get("proposal", ""),
        "normal_tokens": cost(usage[:turns]),
        "p0_tokens": cost(usage[:base]),
        "check_tokens": cost(usage[: base + min(calls, 1)]),
        "tree_tokens": cost(usage),
        "tree_wall": wall,
        "p0_wall": round(wall - log.get("seconds", 0), 6),
        "check_wall": round(wall - log.get("seconds", 0) + log.get("check_seconds", 0), 6),
    }
    for stage, key in (("p0", "percentage"), ("check", "check"), ("tree", "tree")):
        rows = ablate.render(variants[key]["answer"])
        score = evaluate.compare(rows, gold)
        row[stage + "_full"] = int(score["columns_full"])
        row[stage + "_paired"] = int(ablate.paired(rows, gold))
        row[stage + "_exact"] = int(score["exact"])
    row["normal_full"] = row["p0_full"] if not row["extra"] else 0
    if log.get("status") == "judged":
        branch = ablate.render(log["executed"])
        row["branch_full"] = int(evaluate.compare(branch, gold)["columns_full"])
    else:
        row["branch_full"] = ""
    return row


def summarize(rows):
    summary = {
        "n": len(rows),
        "events": dict(Counter(r["status"] for r in rows)),
        "proposals": dict(Counter(str(r["proposal"]) for r in rows if r["calls"])),
        "selected": dict(Counter(r["action"] for r in rows)),
        "extended": [r["task"] for r in rows if r["extra"]],
    }
    for key, value in rows[0].items():
        if isinstance(value, (float, int)) and key != "branch_full":
            summary[key] = round(sum(r[key] for r in rows), 3)
    for stage, old in (("p0", "normal"), ("check", "p0"), ("tree", "check"), ("total", "p0")):
        end = "tree" if stage == "total" else stage
        for delta, label in ((1, "wins"), (-1, "losses")):
            summary[stage + "_" + label] = [
                r["task"] for r in rows if r[end + "_full"] - r[old + "_full"] == delta
            ]
    flagged = [r for r in rows if r["calls"]]
    summary["flagged"] = len(flagged)
    summary["flagged_misses"] = sum(not r["p0_full"] for r in flagged)
    forks = [r for r in rows if r["branch_full"] != "" and r["branch_full"] != r["p0_full"]]
    summary["decisive_pairs"] = len(forks)
    summary["correct_selections"] = sum(r["tree_full"] for r in forks)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("run", "dataset", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    if not (args.run / "summary.json").exists():
        raise ValueError("Study only complete batches")
    rows = [
        analyze(t, args.run, args.dataset)
        for t in DABenchPublicDataset(args.dataset / "input").iter_tasks()
    ]
    manifest = evaluate.read_json(args.run / "manifest.json")
    if sorted(manifest["tasks"]) != sorted(r["task"] for r in rows):
        raise ValueError("Task set mismatch")
    summary = summarize(rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2), encoding="utf8")
    with args.output.with_suffix(".csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(summary)


if __name__ == "__main__":
    main()
