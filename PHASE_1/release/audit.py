"""Recompute public comparisons from local archives without contacting the model."""

import argparse
import json
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path
from statistics import median

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / d) for d in ("src", "experiments")]
import ablate
import checkpoints
import evaluate

from data_agent_baseline.config import load_app_config


def collect(root):
    data = root / "data/public"
    runs = root / "artifacts/runs"
    c = load_app_config(Path("configs/react_baseline.example.yaml"))
    c = replace(c, dataset=replace(c.dataset, root_path=data / "input"))
    final = runs / "cdm_v21_full"
    m = checkpoints.load(final / "manifest.json")
    if checkpoints.fingerprint(c, m["tasks"]) != m["fingerprint"]:
        raise ValueError("V21 fingerprint mismatch")
    for task in m["tasks"]:
        checkpoints.artifact(final / task, task)
    out = {}
    for version, name in [
        ("V0", "20261216T021841Z"),
        ("V17b", "cdm_v17b_full"),
        ("V20", "cdm_v20_full"),
        ("V21", "cdm_v21_full"),
        ("V17c_transfer", "cdm_v17c_transfer"),
        ("V21_transfer", "cdm_v21_transfer"),
        ("V17c_contrast", "cdm_v17c_contrast"),
        ("V21_contrast", "cdm_v21_contrast"),
    ]:
        dataset = root / "artifacts" / (version.split("_")[1] + "_v1") if "_" in version else data
        tasks = sorted(p.name for p in (dataset / "input").glob("task_*"))
        rows = evaluate.report(runs / name, dataset, tasks)["tasks"]
        for r in rows:
            path = runs / name / r["task"]
            r["paired"] = ablate.paired(
                evaluate.table(path / "prediction.csv") if r["valid"] else [],
                evaluate.table(dataset / "output" / r["task"] / "gold.csv"),
            )
            r["tokens"] = r["completion_tokens"] + r["prompt_tokens"]
        s = evaluate.summarize(rows)
        s["paired"] = sum(r["paired"] for r in rows)
        s["tokens"] = sum(r["tokens"] for r in rows)
        print(
            version,
            {
                k: s[k]
                for k in (
                    "n",
                    "valid",
                    "nonempty",
                    "exact",
                    "values",
                    "columns_full",
                    "paired",
                    "mean_column_recall",
                    "tokens",
                    "wall",
                    "wall_median",
                    "wall_p95",
                    "steps",
                    "errors",
                    "retries",
                )
            },
        )
        out[version] = {"run": name, "summary": s, "tasks": rows}
    rows = out["V21"]["tasks"]
    for v in ("V0", "V17b", "V20"):
        old = out[v]["tasks"]
        print(
            v, "to V21", Counter((a["columns_full"], b["columns_full"]) for a, b in zip(old, rows))
        )
    for subset in (
        [r for r in rows if r["columns_full"]],
        [r for r in rows if not r["columns_full"]],
    ):
        print(
            len(subset),
            sum(r["tokens"] for r in subset),
            sum(r["wall"] for r in subset),
            median(r["steps"] for r in subset),
        )
    print(
        "Failures",
        [
            (
                r["task"],
                r["status"],
                r["columns_matched"],
                r["columns_predicted"],
                r["columns_gold"],
            )
            for r in rows
            if not r["columns_full"]
        ],
    )
    traces = [checkpoints.load(final / name / "trace.json") for name in m["tasks"]]
    counts = Counter(step["action"] for trace in traces for step in trace["steps"])
    references = [
        t["task_id"]
        for t in traces
        if t["succeeded"] and "source_step" in t["steps"][-1]["action_input"]
    ]
    print("V21 actions", counts, "terminal references", references)
    out["replay"] = ablate.evaluate(final, data, True)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive", type=Path, help="Local PHASE_1 tree with data and historical runs"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = collect(args.archive.resolve())
    if args.output:
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
