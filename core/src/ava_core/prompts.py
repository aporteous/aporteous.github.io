"""Versioned prompt templates loaded from /prompts.

File layout (either form):
    prompts/<group>/<name>.v<N>.md   - a pinned version
    prompts/<name>.md                - the current version of a prompt whose older
                                       versions are archived as <name>.v<N>.md

The front-matter `version` is authoritative; for `.v<N>.md` files it must match N.

Each file has YAML front-matter followed by a Jinja2 body split into
`# system` and `# user` sections:

    ---
    name: shortlist.consideration_set
    version: 1
    stage: shortlist
    description: ...
    input_variables: [intent, persona]
    output: json            # json | text
    temperature: 0.2
    ---
    # system
    You are ...
    # user
    {{ intent }}

Callers reference prompts by `name` and optionally pin `version`; the loader
returns the highest version by default. The (name, version) pair is recorded on
every LLMCall and Observation so results are reproducible.
"""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from jinja2 import Environment, StrictUndefined
from pydantic import BaseModel, ConfigDict, Field

from ava_core.funnel import FunnelStage
from ava_core.settings import get_settings

_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", re.DOTALL)
_SECTION = re.compile(r"^#\s+(system|user)\s*$", re.MULTILINE | re.IGNORECASE)
_VERSIONED = re.compile(r"^(?P<stem>.+)\.v(?P<version>\d+)\.md$")
_SKIP = {"readme.md"}

_jinja = Environment(undefined=StrictUndefined, autoescape=False, keep_trailing_newline=False)  # noqa: S701 - prompts are not HTML


class PromptMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    version: int = Field(ge=1)
    stage: FunnelStage | None = None
    description: str
    input_variables: list[str] = Field(default_factory=list)
    output: Literal["json", "text"] = "text"
    temperature: float | None = None
    max_tokens: int | None = None
    output_schema: str | None = Field(
        default=None, description="Pydantic model in ava_core.schemas.llm_outputs it satisfies"
    )
    tags: list[str] = Field(default_factory=list)


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class RenderedPrompt(BaseModel):
    name: str
    version: int
    messages: list[ChatMessage]
    output: Literal["json", "text"]
    temperature: float | None
    max_tokens: int | None

    @property
    def sha256(self) -> str:
        joined = "\n".join(f"{m.role}:{m.content}" for m in self.messages)
        return hashlib.sha256(joined.encode()).hexdigest()

    @property
    def version_label(self) -> str:
        return f"v{self.version}"


class PromptTemplate(BaseModel):
    meta: PromptMeta
    system: str
    user: str
    path: Path

    def render(self, **variables: Any) -> RenderedPrompt:
        missing = set(self.meta.input_variables) - variables.keys()
        if missing:
            raise ValueError(f"prompt {self.meta.name} v{self.meta.version} missing {missing}")
        messages = []
        system = _jinja.from_string(self.system).render(**variables).strip()
        if system:
            messages.append(ChatMessage(role="system", content=system))
        messages.append(
            ChatMessage(
                role="user", content=_jinja.from_string(self.user).render(**variables).strip()
            )
        )
        return RenderedPrompt(
            name=self.meta.name,
            version=self.meta.version,
            messages=messages,
            output=self.meta.output,
            temperature=self.meta.temperature,
            max_tokens=self.meta.max_tokens,
        )


def parse_prompt_file(path: Path) -> PromptTemplate:
    raw = path.read_text(encoding="utf-8")
    match = _FRONT_MATTER.match(raw)
    if not match:
        raise ValueError(f"{path}: missing YAML front-matter")
    meta = PromptMeta.model_validate(yaml.safe_load(match.group(1)))
    fn = _VERSIONED.match(path.name)
    if fn and int(fn.group("version")) != meta.version:
        raise ValueError(f"{path}: filename must be <name>.v{meta.version}.md")

    body = match.group(2)
    parts = _SECTION.split(body)
    # parts = [preamble, 'system', text, 'user', text]
    sections: dict[str, str] = {}
    for i in range(1, len(parts) - 1, 2):
        sections[parts[i].lower()] = parts[i + 1].strip()
    if "user" not in sections:
        raise ValueError(f"{path}: missing '# user' section")
    return PromptTemplate(
        meta=meta, system=sections.get("system", ""), user=sections["user"], path=path
    )


class PromptRegistry:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._by_name: dict[str, dict[int, PromptTemplate]] = {}
        for path in sorted(root.rglob("*.md")):
            if path.name.lower() in _SKIP:
                continue
            tpl = parse_prompt_file(path)
            versions = self._by_name.setdefault(tpl.meta.name, {})
            if tpl.meta.version in versions:
                raise ValueError(f"duplicate prompt {tpl.meta.name} v{tpl.meta.version}")
            versions[tpl.meta.version] = tpl

    def get(self, name: str, version: int | None = None) -> PromptTemplate:
        versions = self._by_name.get(name)
        if not versions:
            raise KeyError(f"unknown prompt: {name}")
        if version is None:
            return versions[max(versions)]
        if version not in versions:
            raise KeyError(f"unknown version {version} of prompt {name}")
        return versions[version]

    def names(self) -> list[str]:
        return sorted(self._by_name)

    def all(self) -> list[PromptTemplate]:
        return [t for v in self._by_name.values() for t in v.values()]


@lru_cache(maxsize=1)
def get_registry() -> PromptRegistry:
    return PromptRegistry(get_settings().prompts_dir)
