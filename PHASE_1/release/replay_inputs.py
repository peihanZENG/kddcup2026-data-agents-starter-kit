"""Offline reconstruction of model messages from archived V21/V22 observations.

Use the recorded revision's src on PYTHONPATH. No service calls, executing recorded
actions or reference labels. Message digests are diagnostics, not captured requests.
"""

import argparse
import hashlib
import json
from pathlib import Path

from data_agent_baseline.agents import react
from data_agent_baseline.agents.runtime import AgentRuntimeState, StepRecord
from data_agent_baseline.benchmark.dataset import DABenchPublicDataset
from data_agent_baseline.tools.registry import create_default_tool_registry


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def reconstruct(agent, task, trace):
    if trace["task_id"] != task.task_id:
        raise ValueError("Mismatched task")
    base = react.catalog(task) + react.relations(task) + react.route(task)
    base += react.guidance(task.question)
    base += react.ordinal_hint(task)
    base += react.intent(task.question, base, react.schema_fields(task))
    if hasattr(react, "numeric_hint"):
        base += react.numeric_hint(task)
    state = AgentRuntimeState(inventory=base)
    start = None
    calls = []
    for data in trace["steps"]:
        step = StepRecord(**data)
        if step.observation.get("programmatic"):
            state.steps.append(step)
            continue
        if start is None and react.rescue.stalled(task, state.steps):
            start = len(state.steps)
            context = react.rescue.facts_context(task)
        if len(state.steps) >= agent.config.max_steps and hasattr(react, "restart_messages"):
            messages = react.restart_messages(
                task, state, agent.config.max_steps, agent.config.max_steps + 4 - len(state.steps)
            )
        elif start is None:
            messages = agent._build_messages(task, state)
        else:
            messages = react.rescue.decision_messages(
                task, state, context, start, agent.config.max_steps - len(state.steps)
            )
        calls.append(
            {
                "step": step.step_index,
                "messages": digest([(m.role, m.content) for m in messages]),
                "response": digest(step.raw_response),
                "action": digest([step.action, step.action_input]),
            }
        )
        state.steps.append(step)
        if step.action == "read_doc" and hasattr(react, "anchored_facts"):
            state.inventory = base + react.anchored_facts(task.question, state.steps)
    if len(calls) + trace.get("verification", {}).get("calls", 0) != len(trace["usage"]):
        raise ValueError(f"Inconsistent call count for {task.task_id}")
    return calls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "inputs", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if not (args.run / "summary.json").exists():
        raise ValueError("Use a completed run")
    agent = react.ReActAgent(model=None, tools=create_default_tool_registry())
    print(f"Reconstructing {args.run.name} with {react.__file__}")
    results = {}
    for task in DABenchPublicDataset(args.inputs).iter_tasks():
        path = args.run / task.task_id / "trace.json"
        results[task.task_id] = reconstruct(
            agent, task, json.loads(path.read_text(encoding="utf-8"))
        )
    args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
