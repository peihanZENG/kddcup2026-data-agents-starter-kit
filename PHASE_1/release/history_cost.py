"""Measure bounded history on recorded trajectories with fixed actions and observations.

Run from PHASE_1 with a local run directory and the corresponding input directory.
No credentials, model calls or reference answers are needed.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from data_agent_baseline.agents import rescue
from data_agent_baseline.agents.prompt import build_observation_prompt, summarize_steps
from data_agent_baseline.agents.runtime import StepRecord
from data_agent_baseline.benchmark.dataset import DABenchPublicDataset


def bounded_pair(step):
    response = step.raw_response
    if len(response) > 3500:
        response = response[:3500] + "… [partial history]"
    return len(response) + len(build_observation_prompt(step.observation))


def measure(task, trace):
    if trace["task_id"] != task.task_id:
        raise ValueError("Task and trace do not match")
    steps = []
    counts = Counter()
    in_recovery = False
    for raw in trace["steps"]:
        step = StepRecord(**raw)
        if step.observation.get("programmatic"):
            steps.append(step)
            continue
        in_recovery = in_recovery or rescue.stalled(task, steps)
        if in_recovery:
            counts["recovery_calls"] += 1
        else:
            counts["ordinary_calls"] += 1
            counts["all_pairs"] += sum(map(bounded_pair, steps))
            counts["summarized"] += sum(map(bounded_pair, steps[-2:]))
            if len(steps) > 2:
                counts["summarized"] += len(summarize_steps(steps[:-2]))
                counts["calls_with_summary"] += 1
        steps.append(step)
    if counts["ordinary_calls"] + counts["recovery_calls"] != len(trace["usage"]):
        raise ValueError(f"Call count mismatch for {task.task_id}")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("inputs", type=Path)
    args = parser.parse_args()
    total = Counter()
    unrecorded = []
    for task in DABenchPublicDataset(args.inputs).iter_tasks():
        trace = args.run / task.task_id / "trace.json"
        record = json.loads(trace.read_text(encoding="utf-8"))
        if (
            record["task_id"] == task.task_id
            and not record["succeeded"]
            and not record["steps"]
            and not record.get("usage")
            and "timed out" in (record.get("failure_reason") or "").lower()
        ):
            unrecorded.append(task.task_id)
            continue
        counts = measure(task, record)
        total.update(counts)
        total["tasks"] += 1
        total["tasks_with_savings"] += counts["all_pairs"] > counts["summarized"]
    print(json.dumps({**total, "timeouts_without_history": unrecorded}, indent=2))
    if total["all_pairs"]:
        print(
            f"Reduction in history characters: {1 - total['summarized'] / total['all_pairs']:.2%}"
        )


if __name__ == "__main__":
    main()
