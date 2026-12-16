from __future__ import annotations

import json

from data_agent_baseline.benchmark.schema import PublicTask


REACT_SYSTEM_PROMPT = """
You are a ReAct-style data agent.

You are solving a task from a public dataset. You may only inspect files inside the task's `context/` directory through the provided tools.

Rules:
1. Use tools to inspect the available context before answering.
2. Base your answer only on information you can observe through the provided tools.
3. The task is complete only when you call the `answer` tool.
4. Prefer `answer` with {"source_step":2,"columns":["field"]} to submit the complete result of a successful SQL step by its number. Otherwise provide literal `columns` and `rows`.
5. Always return exactly one JSON object with keys `thought`, `action`, and `action_input`.
6. Always wrap that JSON object in exactly one fenced code block that starts with ```json and ends with ```.
7. Do not output any text before or after the fenced JSON block.

Keep reasoning concise and grounded in the observed data.
""".strip()

RESPONSE_EXAMPLES = """
Example response when you need to inspect the context:
```json
{"thought":"I should inspect the available files first.","action":"list_context","action_input":{"max_depth":4}}
```

Example when SQL result source_step 3 contains the requested column. Submit its rows directly:
```json
{"thought":"Use all rows of the verified query.","action":"answer","action_input":{"source_step":3,"columns":["average_long_shots"]}}
```
""".strip()


def build_system_prompt(tool_descriptions: str, system_prompt: str | None = None) -> str:
    base_prompt = system_prompt or REACT_SYSTEM_PROMPT
    return (
        f"{base_prompt}\n\n"
        "Available tools:\n"
        f"{tool_descriptions}\n\n"
        f"{RESPONSE_EXAMPLES}\n\n"
        "You must always return a single ```json fenced block containing one JSON object "
        "with keys `thought`, `action`, and `action_input`, and no extra text."
    )


def build_task_prompt(task: PublicTask) -> str:
    return (
        f"Question: {task.question}\n"
        "All tool file paths are relative to the task context directory. "
        "When you have the final table, call the `answer` tool."
    )


def build_observation_prompt(observation: dict[str, object]) -> str:
    rendered = json.dumps(observation, ensure_ascii=False, separators=(",", ":"))
    if len(rendered) > 4500:
        rendered = rendered[:4500] + "\n[truncated preview: use full source for computation]"
    return f"Observation:\n{rendered}"


def summarize_steps(steps):
    lines = []
    for step in steps:
        payload = step.observation.get("content", step.observation)
        source = step.action_input.get("path") or step.action_input.get("sql", "")
        evidence = {k: payload[k] for k in ("error", "truncated", "row_count", "columns",
                                             "rows", "output", "preview") if k in payload}
        line = json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))
        if len(line) > 320:
            line = line[:320] + "… [partial]"
        lines.append(f"{step.step_index} {step.action} {str(source)[:120]} ok={step.ok} {line}")
    return "\nPrevious steps (summaries only):\n" + "\n".join(lines)
