"""Test a longer optional request timeout on a frozen P0 batch, without gold data.
The worker time already spent on the primary answer is charged to its deadline.
Writes separate diagnostic records. Does not change predictions in the source run.
"""

import argparse
import sys
from pathlib import Path
from time import perf_counter

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / d) for d in ("src", "experiments")]
import checkpoints

from data_agent_baseline.agents.verifier import verify_candidate
from data_agent_baseline.benchmark.dataset import DABenchPublicDataset
from data_agent_baseline.config import load_app_config
from data_agent_baseline.run.runner import build_model_adapter


class LongerWindow:
    def __init__(self, model, end):
        self.model = model
        self.end = end

    def complete(self, messages):
        return self.model.complete(messages, timeout=min(90, max(1, self.end - perf_counter() - 5)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("run", "inputs", "config", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    cfg = load_app_config(args.config)
    before = checkpoints.load(args.run / "manifest.json")
    if not (args.run / "summary.json").is_file():
        raise ValueError("Require a completed primary batch")
    tasks = list(DABenchPublicDataset(args.inputs.resolve()).iter_tasks())
    if sorted(t.task_id for t in tasks) != sorted(before["tasks"]):
        raise ValueError("Mismatched tasks")
    args.output.mkdir(parents=True, exist_ok=False)
    for task in tasks:
        name = task.task_id
        root = args.run / name
        checkpoints.artifact(root, name)
        src = checkpoints.load(root / "trace.json")
        if "verification" in src:
            raise ValueError("Use a primary-only run")
        elapsed = checkpoints.load(root / "timing.json")["wall_seconds"]
        end = perf_counter() + cfg.run.task_timeout_seconds - elapsed - 10
        model = build_model_adapter(cfg)
        result = verify_candidate(task, src, LongerWindow(model, end), "tree", end)
        log = result.get("verification", {})
        if len(model.usage) != log.get("calls", 0):
            raise ValueError(f"Unmatched calls for {name}")
        checks = {
            "primary_fingerprint": before["fingerprint"],
            "source_trace": checkpoints.digest(root / "trace.json"),
            "task_id": name,
            "verification": log,
            "usage": model.usage,
            "answer": result["answer"],
        }
        checkpoints.write_json(args.output / (name + ".json"), checks)
        if log.get("calls"):
            print(name, log["status"], log["selected"], round(log["seconds"], 2), flush=True)
    print("Finished", len(tasks), "source tasks.")


if __name__ == "__main__":
    main()
