from types import SimpleNamespace
from typing import Any

import pytest
from ava_core import llm_client
from ava_core.funnel import FunnelStage
from ava_core.llm_client import CallContext, LLMError, extract_json
from ava_core.prompts import ChatMessage, RenderedPrompt
from pydantic import BaseModel

PROMPT = RenderedPrompt(
    name="test.prompt",
    version=3,
    messages=[ChatMessage(role="system", content="sys"), ChatMessage(role="user", content="hi")],
    output="json",
    temperature=0.1,
    max_tokens=None,
)
CTX = CallContext(purpose="probe", stage=FunnelStage.SELECT)


def fake_response(text: str, **extra: Any) -> SimpleNamespace:
    message = SimpleNamespace(content=text, annotations=extra.pop("annotations", None))
    return SimpleNamespace(
        id="req-1",
        choices=[SimpleNamespace(message=message)],
        usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7),
        _hidden_params={"response_cost": 0.00123},
        **extra,
    )


def test_complete_logs_everything(monkeypatch: pytest.MonkeyPatch, null_llm_sink: list) -> None:
    seen: dict[str, Any] = {}

    def fake_completion(**kwargs: Any) -> SimpleNamespace:
        seen.update(kwargs)
        return fake_response(
            '{"ok": true}',
            citations=["https://a.test/x"],
            annotations=[
                {"type": "url_citation", "url_citation": {"url": "https://b.test", "title": "B"}}
            ],
        )

    monkeypatch.setattr(llm_client.litellm, "completion", fake_completion)
    result = llm_client.complete(PROMPT, model="openai/gpt-x", ctx=CTX, web_search=True)

    assert result.parse_json() == {"ok": True}
    assert [c.url for c in result.citations] == ["https://a.test/x", "https://b.test"]
    assert seen["response_format"] == {"type": "json_object"}
    assert seen["temperature"] == 0.1
    assert "web_search_options" in seen

    (record,) = null_llm_sink
    assert record.prompt_name == "test.prompt"
    assert record.prompt_version == "v3"
    assert record.model == "openai/gpt-x"
    assert record.provider == "openai"
    assert (record.input_tokens, record.output_tokens) == (11, 7)
    assert float(record.cost_usd) == pytest.approx(0.00123)
    assert record.latency_ms >= 0
    assert record.status == "ok"
    assert record.id == result.llm_call_id


def test_error_is_logged_and_raised(monkeypatch: pytest.MonkeyPatch, null_llm_sink: list) -> None:
    def boom(**_: Any) -> None:
        raise TimeoutError("slow")

    monkeypatch.setattr(llm_client.litellm, "completion", boom)
    with pytest.raises(LLMError) as info:
        llm_client.complete(PROMPT, model="anthropic/x", ctx=CTX)
    (record,) = null_llm_sink
    assert record.status == "error"
    assert "slow" in (record.error or "")
    assert info.value.llm_call_id == record.id


class Out(BaseModel):
    a: int


def test_complete_structured_validates(
    monkeypatch: pytest.MonkeyPatch, null_llm_sink: list
) -> None:
    monkeypatch.setattr(
        llm_client.litellm, "completion", lambda **_: fake_response('{"a": "nope"}')
    )
    with pytest.raises(LLMError, match="validation"):
        llm_client.complete_structured(PROMPT, Out, model="m", ctx=CTX)
    monkeypatch.setattr(
        llm_client.litellm, "completion", lambda **_: fake_response('```json\n{"a": 2}\n```')
    )
    out, _ = llm_client.complete_structured(PROMPT, Out, model="m", ctx=CTX)
    assert out.a == 2


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"x":1}', {"x": 1}),
        ('Sure! {"x": 1} hope that helps', {"x": 1}),
        ("```\n[1,2]\n```", [1, 2]),
    ],
)
def test_extract_json(text: str, expected: Any) -> None:
    assert extract_json(text) == expected


def test_litellm_only_imported_in_llm_client() -> None:
    """Convention guard: no other module may talk to providers directly."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    offenders = [
        str(p.relative_to(root))
        for d in ("core/src", "api/src", "workers/src")
        for p in (root / d).rglob("*.py")
        if p.name != "llm_client.py"
        and any(
            line.strip().startswith(
                (
                    "import litellm",
                    "from litellm",
                    "import openai",
                    "from openai",
                    "import anthropic",
                    "from anthropic",
                )
            )
            for line in p.read_text().splitlines()
        )
    ]
    assert offenders == []
