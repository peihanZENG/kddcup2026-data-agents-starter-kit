"""Offline cumulative ablation. No model calls, extra SQL or changes to old runs."""
import argparse
from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace

from data_agent_baseline.agents.finalize import finalize
from data_agent_baseline.agents.projection import project
from data_agent_baseline.agents.reconcile import percentage_projection, reconcile
from data_agent_baseline.agents.semantics import precision_fix
from data_agent_baseline.agents.submission import resolve_answer
from data_agent_baseline.agents.verifier import replay
from data_agent_baseline.benchmark.dataset import DABenchPublicDataset
from evaluate import compare, normalized, read_json, table


def stages(task, original):
    """Reconstruct the answer, keeping model-time actions and reviews fixed."""
    raw = {k: original[k] for k in ("task_id", "succeeded", "steps")}
    raw["answer"] = None
    if raw["succeeded"]:
        last = raw["steps"][-1]
        if last["action"] != "answer" or not last["ok"]:
            raise ValueError(f"Cannot reconstruct {task.task_id}")
        previous = [SimpleNamespace(**s) for s in raw["steps"][:-1]]
        payload = last["action_input"]
        answer = resolve_answer(payload, previous)
        raw["answer"] = {k: answer[k] for k in ("columns", "rows")}
    yield "submitted", raw
    if raw["succeeded"] and "source_step" not in payload and not last["observation"].get("programmatic"):
        raw = {**raw, "answer": precision_fix(task.question, raw["answer"], previous)}
    yield "precision", raw
    result = finalize(task.question, raw)
    yield "normalized", result
    result = project(task.question, result)
    yield "projected", result
    result = reconcile(task, result)
    yield "enumerated", result
    result = percentage_projection(task.question, result)
    yield "percentage", result
    log = original.get("verification", {})
    yield "check", {**result, "answer": replay(result["answer"], log, allow_test=False)}
    yield "tree", {**result, "answer": replay(result["answer"], log)}
    yield "archived", original


def render(answer):
    if not answer:
        return []
    return [tuple(answer["columns"])] + [
        tuple("" if v is None else str(v) for v in row) for row in answer["rows"]
    ]


def paired(rows, gold):
    """Keep column order and entire normalized tuples. Ignore row order and headers."""
    def bag(values):
        return Counter(tuple(map(normalized, row)) for row in values[1:])

    return bool(len(rows) > 1 and len(rows[0]) == len(gold[0]) and bag(rows) == bag(gold))


def evaluate(root, dataset, require_same=False):
    data = DABenchPublicDataset(dataset / "input")
    counts = {}
    for task in data.iter_tasks():
        name = task.task_id
        folder = root / name
        trace = read_json(folder / "trace.json")
        if trace["task_id"] != name:
            raise ValueError(name)
        variants = list(stages(task, trace))
        if require_same and variants[-2][1]["answer"] != trace["answer"]:
            raise ValueError(f"Replay differs from archived result for {name}")
        gold = table(dataset / "output" / name / "gold.csv")
        prior = None
        for stage, result in variants:
            rows = render(result["answer"])
            if stage == "archived" and rows and rows != table(folder / "prediction.csv"):
                raise ValueError(f"Archived CSV differs for {name}")
            score = compare(rows, gold)
            item = counts.setdefault(stage, dict(full=0, recall=0, paired=0, exact=0,
                                                changed=[], gained=[], lost=[]))
            item["full"] += score["columns_full"]
            item["recall"] += score["column_recall"]
            item["paired"] += paired(rows, gold)
            item["exact"] += score["exact"]
            if prior and rows != prior[0]:
                item["changed"].append(name)
                if score["columns_full"] != prior[1]:
                    item["gained" if score["columns_full"] else "lost"].append(name)
            prior = rows, score["columns_full"]
    for item in counts.values():
        item["recall"] = round(item["recall"] / len(data.task_dirs()), 6)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--dataset", type=Path, default=Path("data/public"))
    parser.add_argument("--require-same", action="store_true")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.root, args.dataset, args.require_same), indent=2))
