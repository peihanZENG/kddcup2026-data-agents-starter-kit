from __future__ import annotations

import json
import re
from dataclasses import dataclass

from data_agent_baseline.agents.model import ModelAdapter, ModelMessage, ModelStep
from data_agent_baseline.agents.enumeration import agreed_records
from data_agent_baseline.agents.prompt import (
    REACT_SYSTEM_PROMPT,
    build_observation_prompt,
    build_system_prompt,
    build_task_prompt,
    summarize_steps,
    query_observation,
)
from data_agent_baseline.agents.runtime import AgentRunResult, AgentRuntimeState, StepRecord
from data_agent_baseline.agents.routing import recovery, route
from data_agent_baseline.agents import rescue
from data_agent_baseline.agents.integrity import challenge, restart_messages, check_restart
from data_agent_baseline.agents.guards import anchored_facts, numeric_hint, retry_hint
from data_agent_baseline.agents.ordinal import ordinal_hint
from data_agent_baseline.agents.intent import conflict, intent
from data_agent_baseline.agents.submission import resolve_answer
from data_agent_baseline.agents.semantics import guidance, precision_fix, review, review_step
from data_agent_baseline.benchmark.schema import PublicTask
from data_agent_baseline.tools.catalog import catalog
from data_agent_baseline.tools.query import relations, schema_fields
from data_agent_baseline.tools.registry import ToolRegistry


@dataclass(frozen=True, slots=True)
class ReActAgentConfig:
    max_steps: int = 16
    recovery_steps: int = 0


def _strip_json_fence(raw_response: str) -> str:
    text = raw_response.strip()
    fence_match = re.search(r"```json\s*(.*?)\s*```", text, flags=re.IGNORECASE | re.DOTALL)
    if fence_match is not None:
        return fence_match.group(1).strip()
    generic_fence_match = re.search(r"```\s*(.*?)\s*```", text, flags=re.DOTALL)
    if generic_fence_match is not None:
        return generic_fence_match.group(1).strip()
    return text


def _load_single_json_object(text: str) -> dict[str, object]:
    payload, end = json.JSONDecoder().raw_decode(text)
    remainder = text[end:].strip()
    if remainder:
        cleaned_remainder = re.sub(r"(?:\\[nrt])+", "", remainder).strip()
        if cleaned_remainder:
            raise ValueError("Model response must contain only one JSON object.")
    if not isinstance(payload, dict):
        raise ValueError("Model response must be a JSON object.")
    return payload


def parse_model_step(raw_response: str) -> ModelStep:
    normalized = _strip_json_fence(raw_response)
    payload = _load_single_json_object(normalized)

    thought = payload.get("thought", "")
    action = payload.get("action")
    action_input = payload.get("action_input", {})
    if not isinstance(thought, str):
        raise ValueError("thought must be a string.")
    if not isinstance(action, str) or not action:
        raise ValueError("action must be a non-empty string.")
    if action == "execute_python" and isinstance(action_input, str):
        action_input = {"code": action_input}
    if action == "execute_python" and not action_input and isinstance(payload.get("code"), str):
        action_input = {"code": payload["code"]}
    if not isinstance(action_input, dict):
        raise ValueError("action_input must be a JSON object.")

    return ModelStep(
        thought=thought,
        action=action,
        action_input=action_input,
        raw_response=raw_response,
    )


class ReActAgent:
    def __init__(
        self,
        *,
        model: ModelAdapter,
        tools: ToolRegistry,
        config: ReActAgentConfig | None = None,
        system_prompt: str | None = None,
    ) -> None:
        self.model = model
        self.tools = tools
        self.config = config or ReActAgentConfig()
        self.system_prompt = system_prompt or REACT_SYSTEM_PROMPT

    def _build_messages(self, task: PublicTask, state: AgentRuntimeState) -> list[ModelMessage]:
        system_content = build_system_prompt(
            self.tools.describe_for_prompt(),
            system_prompt=self.system_prompt,
        )
        messages = [ModelMessage(role="system", content=system_content)]
        content = build_task_prompt(task) + "\n" + state.inventory
        if len(state.steps) > 2:
            content += summarize_steps(state.steps[:-2])
        messages.append(ModelMessage(role="user", content=content))
        for step in state.steps[-2:]:
            response = step.raw_response
            if len(response) > 3500:
                response = response[:3500] + "… [partial history]"
            messages.append(ModelMessage(role="assistant", content=response))
            messages.append(
                ModelMessage(role="user", content=build_observation_prompt(step.observation))
            )
        cue = recovery(state.steps, self.config.max_steps - len(state.steps))
        cue = (cue or "") + retry_hint(state.steps)
        if cue:
            messages[-1] = ModelMessage(role="user", content=messages[-1].content + cue)
        return messages

    def run(self, task: PublicTask) -> AgentRunResult:
        state = AgentRuntimeState(inventory=catalog(task) + relations(task) + route(task))
        state.inventory += guidance(task.question)
        state.inventory += ordinal_hint(task)
        schema = schema_fields(task)
        state.inventory += intent(task.question, state.inventory, schema)
        state.inventory += numeric_hint(task)
        inventory = state.inventory
        rescue_start = None
        normal = self.config.max_steps
        cap = normal + min(6, max(0, self.config.recovery_steps))
        for step_index in range(1, cap + 1):
            restart = step_index > normal
            if step_index == normal + 1:
                rescue_start = normal
            agreed = agreed_records(task.question, state.steps)
            if agreed and not restart and "answer" in self.tools.handlers:
                payload, references = agreed
                result = self.tools.execute(task, "answer", payload)
                observation = {"ok": result.ok, "tool": "answer", "content": result.content,
                               "programmatic": True, "source_steps": references}
                state.steps.append(StepRecord(step_index, "", "answer", payload, "",
                                              observation, result.ok))
                if result.is_terminal:
                    state.answer = result.answer
                    break
                continue
            if rescue_start is None and rescue.stalled(task, state.steps):
                rescue_start = len(state.steps)
                context = rescue.facts_context(task)
            messages = (restart_messages(task, state, normal, cap - len(state.steps)) if restart else
                        self._build_messages(task, state) if rescue_start is None else
                        rescue.decision_messages(task, state, context, rescue_start,
                                                 self.config.max_steps - len(state.steps)))
            raw_response = self.model.complete(messages)
            try:
                model_step = parse_model_step(raw_response)
                payload = model_step.action_input
                if rescue_start is not None:
                    payload = rescue.validate(model_step, state.steps, rescue_start, task.question)
                    if restart and model_step.action == "query_data":
                        check_restart(payload["sql"], state.steps)
                    if model_step.action == "missing_evidence":
                        state.failure_reason = "Missing evidence: " + payload["reason"][:400]
                        state.steps.append(StepRecord(
                            step_index, "", model_step.action, payload, raw_response,
                            {"ok": True, "rescue": True, "content": payload}, True))
                        break
                precision_restored = False
                if model_step.action == "answer":
                    payload = resolve_answer(payload, state.steps)
                    if "source_step" not in model_step.action_input:
                        checked = precision_fix(task.question, payload, state.steps)
                        precision_restored = checked is not payload
                        payload = checked
                    if rescue_start is None and step_index <= normal - 2:
                        feedback = challenge(task.question, payload, state.steps, schema)
                        if not feedback and step_index <= normal - 4:
                            feedback = review(task.question, payload, state.steps, schema)
                        if feedback:
                            state.steps.append(review_step(step_index, raw_response, feedback))
                            continue
                tool_result = self.tools.execute(task, model_step.action, payload)
                observation = {
                    "ok": tool_result.ok,
                    "tool": model_step.action,
                    "content": tool_result.content,
                }
                if precision_restored:
                    observation["precision_restored"] = True
                if rescue_start is not None:
                    observation["rescue"] = True
                if model_step.action in {"query_data", "execute_context_sql"}:
                    observation = query_observation(observation, step_index)
                    warning = conflict(task.question, str(payload["sql"]),
                                       tool_result.content["columns"], schema)
                    if warning and not any(s.observation.get("semantic_check") == warning
                                           for s in state.steps):
                        observation = {"semantic_check": warning, **observation}
                step_record = StepRecord(
                    step_index=step_index,
                    thought=model_step.thought,
                    action=model_step.action,
                    action_input=payload if model_step.action == "query_data" else model_step.action_input,
                    raw_response=raw_response,
                    observation=observation,
                    ok=tool_result.ok,
                )
                state.steps.append(step_record)
                if model_step.action == "read_doc":
                    state.inventory = inventory + anchored_facts(task.question, state.steps)
                if tool_result.is_terminal:
                    state.answer = tool_result.answer
                    break
            except Exception as exc:
                observation = {
                    "ok": False,
                    "error": str(exc),
                }
                state.steps.append(
                    StepRecord(
                        step_index=step_index,
                        thought="",
                        action="__error__",
                        action_input={},
                        raw_response=raw_response,
                        observation=observation,
                        ok=False,
                    )
                )

        if state.answer is None and state.failure_reason is None:
            state.failure_reason = "Agent did not submit an answer within max_steps."

        return AgentRunResult(
            task_id=task.task_id,
            answer=state.answer,
            steps=list(state.steps),
            failure_reason=state.failure_reason,
        )
