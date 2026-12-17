from __future__ import annotations

import contextvars
import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


@dataclass
class CallRecord:
    stage: str
    latency_ms: float
    input_tokens: int
    output_tokens: int
    ok: bool = True
    model: str = ""


@dataclass
class RunTrace:
    """Collects per-call metrics for one request; read by observability."""

    calls: list[CallRecord] = field(default_factory=list)


_trace: contextvars.ContextVar[RunTrace | None] = contextvars.ContextVar("trace", default=None)


def start_trace() -> RunTrace:
    trace = RunTrace()
    _trace.set(trace)
    return trace


def current_trace() -> RunTrace | None:
    return _trace.get()


def coerce_tool_input(schema: type[BaseModel], data: Any) -> Any:
    """Repair two common slips from smaller models before validating.

    - the answer nested under one wrapper key (`{"result": {...}}`)
    - a list/object field sent as a JSON string (`"days": "[{...}]"`)
    """
    if not isinstance(data, dict):
        return data
    fields = schema.model_fields
    if (
        len(data) == 1
        and next(iter(data)) not in fields
        and isinstance(next(iter(data.values())), dict)
    ):
        data = next(iter(data.values()))
    fixed = {}
    for key, value in data.items():
        if key in fields and isinstance(value, str) and value.lstrip()[:1] in ("[", "{"):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        if key in fields and isinstance(value, str) and "list" in str(fields[key].annotation):
            value = [value] if value.strip() else []  # a lone string where a list was expected
        fixed[key] = value
    return fixed


class LLM(Protocol):
    async def structured(
        self, *, stage: str, system: str, user: str, schema: type[T], max_tokens: int | None = None
    ) -> T: ...


class AnthropicLLM:
    """Claude via forced tool use, so every answer is validated against a pydantic schema."""

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        import anthropic

        settings = get_settings()
        key = api_key or settings.anthropic_api_key
        if not key:
            raise LLMError("ANTHROPIC_API_KEY is not set. Add it to backend/.env.")
        self.model = model or settings.model
        self.pinned = model is not None  # an explicit model (e.g. an eval) is used for every stage
        self.client = anthropic.AsyncAnthropic(api_key=key, max_retries=3, timeout=120)

    def model_for(self, stage: str) -> str:
        """Cheap model for light extraction stages, unless a model was pinned explicitly."""
        settings = get_settings()
        fast = {x.strip() for x in settings.fast_stages.split(",") if x.strip()}
        if self.pinned or stage not in fast or not settings.fast_model:
            return self.model
        return settings.fast_model

    async def structured(
        self, *, stage: str, system: str, user: str, schema: type[T], max_tokens: int | None = None
    ) -> T:
        settings = get_settings()
        tool: dict[str, Any] = {
            "name": "respond",
            "description": f"Return the {schema.__name__} result.",
            "input_schema": schema.model_json_schema(),
        }
        messages: list[Any] = [{"role": "user", "content": user}]
        last_error = ""
        for _ in range(2):
            trace = current_trace()
            if trace and len(trace.calls) >= settings.max_llm_calls_per_request:
                raise LLMError("per-request model call limit reached")
            model = self.model_for(stage)
            started = time.perf_counter()
            resp = await self.client.messages.create(  # type: ignore[call-overload]
                model=model,
                max_tokens=max_tokens or settings.max_output_tokens,
                # This model rejects forced tool_choice, so use auto and instruct it instead.
                system=f"{system}\n\nAnswer ONLY by calling the `respond` tool exactly once.",
                messages=messages,
                tools=[tool],  # type: ignore[list-item]
            )
            latency = (time.perf_counter() - started) * 1000
            block = next((b for b in resp.content if b.type == "tool_use"), None)
            try:
                if resp.stop_reason == "max_tokens":
                    raise LLMError("answer was cut off (max_tokens)")
                if block is None:
                    raise LLMError("model returned no tool call")
                result = schema.model_validate(coerce_tool_input(schema, block.input))
            except (ValidationError, LLMError) as exc:
                last_error = str(exc)[:600]
                if trace:
                    trace.calls.append(
                        CallRecord(
                            stage,
                            latency,
                            resp.usage.input_tokens,
                            resp.usage.output_tokens,
                            False,
                            model,
                        )
                    )
                messages = [
                    {"role": "user", "content": user},
                    {
                        "role": "user",
                        "content": f"Your previous answer was unusable: {last_error}\n"
                        "Call the `respond` tool with a corrected, complete answer.",
                    },
                ]
                continue
            if trace:
                trace.calls.append(
                    CallRecord(
                        stage,
                        latency,
                        resp.usage.input_tokens,
                        resp.usage.output_tokens,
                        True,
                        model,
                    )
                )
            return result
        raise LLMError(f"{stage}: model output failed validation twice: {last_error}")
