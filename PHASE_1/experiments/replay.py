"""Replay only the final table transformation. Does not run a model or load references."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from data_agent_baseline.agents.finalize import finalize
from data_agent_baseline.agents.projection import project
from data_agent_baseline.agents.reconcile import percentage_projection, reconcile
from data_agent_baseline.benchmark.dataset import DABenchPublicDataset
from data_agent_baseline.run.runner import _write_task_outputs, create_run_output_dir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("run_id")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--percentage-only", action="store_true",
                      help="Check verified percentage projections only.")
    mode.add_argument("--reconcile-only", action="store_true",
                        help="Only check final evidence. Can re-execute a read-only source query.")
    mode.add_argument("--projection-only", action="store_true",
                        help="Accept traces already normalized by V9")
    parser.add_argument("--input", type=Path, default=Path("data/public/input"))
    args = parser.parse_args()
    tasks = DABenchPublicDataset(args.input).iter_tasks()
    if not tasks or not all((args.source / task.task_id / "trace.json").exists() for task in tasks):
        parser.error("Require a complete source run")
    _, output = create_run_output_dir(args.source.parent, run_id=args.run_id)
    meta = {"source": args.source.name, "tasks": len(tasks), "new_model_calls": 0, "changed": {}}
    started = perf_counter()
    for task in tasks:
        path = args.source / task.task_id / "trace.json"
        trace = json.loads(path.read_text(encoding="utf-8"))
        if trace["task_id"] != task.task_id or ("normalization" in trace and not (
                args.projection_only or args.reconcile_only or args.percentage_only)):
            raise ValueError("Expected an original, unnormalized source trace")
        if args.percentage_only:
            result = percentage_projection(task.question, trace)
        elif args.reconcile_only:
            result = reconcile(task, trace)
            if audit := result.get("reconciliation"):
                meta.setdefault("checks", {})[task.task_id] = {
                    k: v for k, v in audit.items() if k not in {"original_answer", "sql"}}
        else:
            result = trace if args.projection_only else finalize(task.question, trace)
            result = project(task.question, result)
        if result.get("answer") != trace.get("answer"):
            meta["changed"][task.task_id] = {
                k: result[k] for k in ("normalization", "projection", "percentage_projection")
                if k in result and k not in trace}
        # Usage and internal times belong to the source. Do not invent a new inference time.
        _write_task_outputs(task.task_id, output, {**result, "replayed_from": args.source.name})
    meta["replay_seconds"] = round(perf_counter() - started, 4)
    (output / "replay.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
