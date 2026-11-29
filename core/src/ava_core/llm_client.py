"""The ONE place the codebase talks to LLMs.

Every completion and embedding goes through `complete`, `complete_structured`
or `embed`. Each call is routed via LiteLLM (OpenAI, Anthropic, Gemini, Azure
OpenAI, Perplexity, ...) and logged with: prompt (name, version, hash and — if
enabled — full text), model, tokens, cost and latency. Logs go to structlog and
to the `llm_calls` table via a pluggable sink.

Do not import `litellm` (or any provider SDK) anywhere else.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from decimal import Decimal
from typing import Any, Protocol

import litellm
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ava_core.funnel import FunnelStage
from ava_core.log import get_logger
from ava_core.prompts import ChatMessage, RenderedPrompt
from ava_core.settings import get_settings

log = get_logger(__name__)

litellm.drop_params = True  # tolerate params some providers don't accept (e.g. temperature)
litellm.telemetry = False


class CallContext(BaseModel):
    """Who is calling and why — attached to the audit log."""

    model_config = ConfigDict(frozen=True)

    purpose: str = Field(description="probe | judge | extract | summarise | embed")
    run_id: uuid.UUID | None = None
    stage: FunnelStage | None = None


class Citation(BaseModel):
    url: str
    title: str | None = None


class LLMCallRecord(BaseModel):
    """What gets logged for every call (mirrors the llm_calls table)."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    run_id: uuid.UUID | None
    stage: FunnelStage | None
    purpose: str
    model: str
    provider: str | None
    prompt_name: str | None
    prompt_version: str | None
    prompt_hash: str
    messages: list[dict[str, Any]] | None
    response_text: str | None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    latency_ms: int
    status: str
    error: str | None = None
    provider_request_id: str | None = None


class LLMResult(BaseModel):
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int
    citations: list[Citation] = Field(default_factory=list)
    llm_call_id: uuid.UUID
    prompt_name: str | None = None
    prompt_version: str | None = None

    def parse_json(self) -> Any:
        return extract_json(self.text)


class LLMError(RuntimeError):
    def __init__(self, message: str, llm_call_id: uuid.UUID) -> None:
        super().__init__(message)
        self.llm_call_id = llm_call_id


# --------------------------------------------------------------------------- sinks


class LLMCallSink(Protocol):
    def write(self, record: LLMCallRecord) -> None: ...


class DbSink:
    """Persists to llm_calls in its own transaction so audit rows survive caller rollbacks."""

    def write(self, record: LLMCallRecord) -> None:
        from ava_core.db.models import LLMCall
        from ava_core.db.session import session_scope

        try:
            with session_scope() as session:
                session.add(LLMCall(**record.model_dump()))
        except Exception:  # never let audit logging break a run
            log.exception("llm_call.persist_failed", llm_call_id=str(record.id))


class NullSink:
    def write(self, record: LLMCallRecord) -> None:
        return None


_sink: LLMCallSink = DbSink()


def set_sink(sink: LLMCallSink) -> None:
    global _sink
    _sink = sink


# --------------------------------------------------------------------------- public API


def complete(
    prompt: RenderedPrompt,
    *,
    model: str,
    ctx: CallContext,
    params: dict[str, Any] | None = None,
    system_override: str | None = None,
    web_search: bool = False,
) -> LLMResult:
    """Run a chat completion for a rendered, versioned prompt."""
    settings = get_settings()
    messages = list(prompt.messages)
    if system_override:
        messages = [ChatMessage(role="system", content=system_override)] + [
            m for m in messages if m.role != "system"
        ]
    payload = [m.model_dump() for m in messages]

    kwargs: dict[str, Any] = {
        "timeout": settings.llm_timeout_s,
        "num_retries": settings.llm_num_retries,
    }
    if prompt.temperature is not None:
        kwargs["temperature"] = prompt.temperature
    if prompt.max_tokens is not None:
        kwargs["max_tokens"] = prompt.max_tokens
    if prompt.output == "json":
        kwargs["response_format"] = {"type": "json_object"}
    if web_search:
        kwargs["web_search_options"] = {"search_context_size": "medium"}
    kwargs.update(params or {})

    started = time.perf_counter()
    record_base = {
        "run_id": ctx.run_id,
        "stage": ctx.stage,
        "purpose": ctx.purpose,
        "model": model,
        "provider": _provider(model),
        "prompt_name": prompt.name,
        "prompt_version": prompt.version_label,
        "prompt_hash": _hash_messages(payload),
        "messages": payload if settings.llm_log_prompt_text else None,
    }
    try:
        response = litellm.completion(model=model, messages=payload, **kwargs)
    except Exception as exc:
        record = LLMCallRecord(
            **record_base,
            response_text=None,
            latency_ms=_ms_since(started),
            status="error",
            error=f"{type(exc).__name__}: {exc}",
        )
        _emit(record)
        raise LLMError(str(exc), record.id) from exc

    text = _message_text(response)
    usage = getattr(response, "usage", None)
    record = LLMCallRecord(
        **record_base,
        response_text=text if settings.llm_log_prompt_text else None,
        input_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
        output_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
        cost_usd=_cost(response),
        latency_ms=_ms_since(started),
        status="ok",
        provider_request_id=getattr(response, "id", None),
    )
    _emit(record)
    return LLMResult(
        text=text,
        model=model,
        input_tokens=record.input_tokens,
        output_tokens=record.output_tokens,
        cost_usd=record.cost_usd,
        latency_ms=record.latency_ms,
        citations=_citations(response),
        llm_call_id=record.id,
        prompt_name=prompt.name,
        prompt_version=prompt.version_label,
    )


def complete_structured[T: BaseModel](
    prompt: RenderedPrompt,
    schema: type[T],
    *,
    model: str | None = None,
    ctx: CallContext,
    params: dict[str, Any] | None = None,
) -> tuple[T, LLMResult]:
    """Completion whose JSON output is validated into a pydantic model."""
    result = complete(prompt, model=model or get_settings().llm_judge_model, ctx=ctx, params=params)
    try:
        return schema.model_validate(result.parse_json()), result
    except (ValueError, ValidationError) as exc:
        raise LLMError(
            f"{prompt.name} {prompt.version_label}: output failed "
            f"{schema.__name__} validation: {exc}",
            result.llm_call_id,
        ) from exc


def embed(texts: list[str], *, ctx: CallContext, model: str | None = None) -> list[list[float]]:
    """Embed texts; logged like any other call (prompt_name='embedding')."""
    settings = get_settings()
    model = model or settings.llm_embedding_model
    started = time.perf_counter()
    base = {
        "run_id": ctx.run_id,
        "stage": ctx.stage,
        "purpose": ctx.purpose,
        "model": model,
        "provider": _provider(model),
        "prompt_name": "embedding",
        "prompt_version": None,
        "prompt_hash": hashlib.sha256("\n".join(texts).encode()).hexdigest(),
        "messages": None,
        "response_text": None,
    }
    try:
        response = litellm.embedding(model=model, input=texts, timeout=settings.llm_timeout_s)
    except Exception as exc:
        record = LLMCallRecord(
            **base, latency_ms=_ms_since(started), status="error", error=str(exc)
        )
        _emit(record)
        raise LLMError(str(exc), record.id) from exc
    usage = getattr(response, "usage", None)
    _emit(
        LLMCallRecord(
            **base,
            input_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
            cost_usd=_cost(response),
            latency_ms=_ms_since(started),
            status="ok",
        )
    )
    return [list(item["embedding"]) for item in response.data]


# --------------------------------------------------------------------------- helpers


def extract_json(text: str) -> Any:
    """Parse JSON from a model reply, tolerating ```json fences and leading prose."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[1] if "\n" in stripped else ""
        stripped = stripped.rsplit("```", 1)[0]
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        start = min((i for i in (stripped.find("{"), stripped.find("[")) if i >= 0), default=-1)
        if start < 0:
            raise ValueError("no JSON found in model output") from None
        end = max(stripped.rfind("}"), stripped.rfind("]"))
        return json.loads(stripped[start : end + 1])


def _emit(record: LLMCallRecord) -> None:
    log.info(
        "llm_call",
        llm_call_id=str(record.id),
        run_id=str(record.run_id) if record.run_id else None,
        stage=record.stage,
        purpose=record.purpose,
        model=record.model,
        prompt=f"{record.prompt_name}@{record.prompt_version}",
        prompt_hash=record.prompt_hash[:12],
        input_tokens=record.input_tokens,
        output_tokens=record.output_tokens,
        cost_usd=float(record.cost_usd),
        latency_ms=record.latency_ms,
        status=record.status,
        error=record.error,
    )
    if record.messages:
        log.debug("llm_call.prompt", llm_call_id=str(record.id), messages=record.messages)
    _sink.write(record)


def _hash_messages(messages: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()


def _ms_since(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _provider(model: str) -> str | None:
    return model.split("/", 1)[0] if "/" in model else None


def _cost(response: Any) -> Decimal:
    try:
        hidden = getattr(response, "_hidden_params", {}) or {}
        cost = hidden.get("response_cost")
        if cost is None:
            cost = litellm.completion_cost(completion_response=response)
        return Decimal(str(round(float(cost or 0), 6)))
    except Exception:  # unknown model pricing etc.
        return Decimal(0)


def _message_text(response: Any) -> str:
    try:
        content = response.choices[0].message.content
    except (AttributeError, IndexError):
        return ""
    return content or ""


def _citations(response: Any) -> list[Citation]:
    """Normalise citations across providers (Perplexity `citations`, OpenAI url annotations)."""
    found: dict[str, Citation] = {}
    for url in getattr(response, "citations", None) or []:
        if isinstance(url, str):
            found.setdefault(url, Citation(url=url))
    try:
        annotations = response.choices[0].message.annotations or []
    except (AttributeError, IndexError):
        annotations = []
    for ann in annotations:
        data = ann if isinstance(ann, dict) else getattr(ann, "__dict__", {})
        cite = data.get("url_citation") or data
        url = cite.get("url") if isinstance(cite, dict) else None
        if url:
            found.setdefault(url, Citation(url=url, title=cite.get("title")))
    return list(found.values())
