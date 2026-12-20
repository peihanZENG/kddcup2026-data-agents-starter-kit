from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from openai import APIError, DefaultHttpxClient, OpenAI


@dataclass(frozen=True, slots=True)
class ModelMessage:
    role: str
    content: str


@dataclass(frozen=True, slots=True)
class ModelStep:
    thought: str
    action: str
    action_input: dict[str, Any]
    raw_response: str


class ModelAdapter(Protocol):
    def complete(self, messages: list[ModelMessage]) -> str:
        raise NotImplementedError


class OpenAIModelAdapter:
    def __init__(
        self,
        *,
        model: str,
        api_base: str,
        api_key: str,
        temperature: float,
    ) -> None:
        self.model = model
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.temperature = temperature
        self.usage: list[dict[str, int | None]] = []

    def complete(self, messages: list[ModelMessage], *, timeout=None) -> str:
        if not self.api_key:
            raise RuntimeError("Missing model API key in config.agent.api_key.")

        attempts = 0

        def count_request(request):
            nonlocal attempts
            attempts += 1

        client = OpenAI(
            http_client=DefaultHttpxClient(event_hooks={"request": [count_request]}),
            api_key=self.api_key,
            base_url=self.api_base,
            **({"timeout": timeout, "max_retries": 0} if timeout else {}),
        )

        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=[{"role": message.role, "content": message.content} for message in messages],
                temperature=self.temperature
            )
        except APIError as exc:
            self.usage.append({"prompt_tokens": None, "completion_tokens": None,
                               "retries": max(0, attempts - 1)})
            raise RuntimeError(f"Model request failed: {exc}") from exc
        finally:
            client.close()

        usage = getattr(response, "usage", None)
        self.usage.append({
            "prompt_tokens": getattr(usage, "prompt_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None),
            "retries": max(0, attempts - 1),
        })
        choices = response.choices or []
        if not choices:
            raise RuntimeError("Model response missing choices.")
        content = choices[0].message.content
        if not isinstance(content, str):
            raise RuntimeError("Model response missing text content.")
        return content


class ScriptedModelAdapter:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)

    def complete(self, messages: list[ModelMessage]) -> str:
        del messages
        if not self._responses:
            raise RuntimeError("No scripted model responses remaining.")
        return self._responses.pop(0)
