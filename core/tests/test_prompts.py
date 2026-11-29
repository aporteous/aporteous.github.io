import json
import re
from pathlib import Path

import pytest
from ava_core.prompts import PromptRegistry, parse_prompt_file
from ava_core.settings import get_settings

DUMMY = {
    "brand_name": "Acme",
    "domain": "acme.test",
    "pages": [{"url": "https://acme.test", "title": "Home", "text": "We sell anvils."}],
    "intent": "best anvil supplier?",
    "persona": {"name": "Wile", "description": "A coyote on a budget"},
    "profile": {"summary": "Anvils"},
    "answer": "Acme sells anvils.",
    "action": "buy an anvil",
    "expected_actions": ["buy"],
    "scores": [{"stage": "build", "value": 50}],
    "root_url": "https://acme.test/",
    "market": {"country": "GB", "language": "en-GB"},
    "evidence": [
        {"url": "https://acme.test/", "page_type": "home", "heading": "Hi", "text": "Anvils."}
    ],
    "highlights": ["something notable"],
}


def test_all_prompts_parse_and_render() -> None:
    registry = PromptRegistry(get_settings().prompts_dir)
    assert registry.names(), "no prompts found"
    for tpl in registry.all():
        rendered = tpl.render(**{k: DUMMY[k] for k in tpl.meta.input_variables})
        assert rendered.messages[-1].role == "user"
        assert rendered.messages[-1].content.strip()
        assert len(rendered.sha256) == 64


def test_expected_prompts_exist() -> None:
    names = set(PromptRegistry(get_settings().prompts_dir).names())
    for required in [
        "proposition_extractor",
        "competitor_finder",
        "retrieve.discovery_query",
        "read.describe_brand",
        "shortlist.consideration_set",
        "select.choose_one",
        "act.complete_action",
        "judge.proposition_fidelity",
        "judge.action_completion",
        "report.executive_summary",
    ]:
        assert required in names


def _write(tmp: Path, name: str, body: str) -> Path:
    path = tmp / name
    path.write_text(body)
    return path


def test_latest_version_wins_and_pinning(tmp_path: Path) -> None:
    for v in (1, 2):
        _write(
            tmp_path,
            f"x.v{v}.md",
            f"---\nname: t.x\nversion: {v}\ndescription: d\n---\n# user\nversion {v}\n",
        )
    reg = PromptRegistry(tmp_path)
    assert reg.get("t.x").meta.version == 2
    assert reg.get("t.x", 1).render().messages[0].content == "version 1"


def test_missing_variable_fails(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "x.v1.md",
        "---\nname: t.x\nversion: 1\ndescription: d\ninput_variables: [a]\n---\n# user\n{{ a }}\n",
    )
    with pytest.raises(ValueError, match="missing"):
        parse_prompt_file(path).render()


def test_filename_version_mismatch(tmp_path: Path) -> None:
    path = _write(
        tmp_path, "x.v2.md", "---\nname: t.x\nversion: 1\ndescription: d\n---\n# user\nhi\n"
    )
    with pytest.raises(ValueError, match="filename"):
        parse_prompt_file(path)


def test_unknown_front_matter_key_rejected(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "x.v1.md",
        "---\nname: t.x\nversion: 1\ndescription: d\nbogus: 1\n---\n# user\nhi\n",
    )
    with pytest.raises(ValueError):
        parse_prompt_file(path)


def test_embedded_output_schemas_match_pydantic() -> None:
    """Prompts that embed a JSON schema must match their pydantic model exactly.

    Regenerate with: uv run python -m ava_core.schemas.export <ModelName>
    """
    from ava_core.schemas import llm_outputs

    registry = PromptRegistry(get_settings().prompts_dir)
    checked = 0
    for tpl in registry.all():
        if not tpl.meta.output_schema:
            continue
        model = getattr(llm_outputs, tpl.meta.output_schema)
        block = re.search(r"```json\n(.*?)\n```", tpl.user, re.DOTALL)
        assert block, f"{tpl.path}: output_schema set but no ```json schema block"
        assert json.loads(block.group(1)) == model.model_json_schema(), (
            f"{tpl.path}: schema drifted from {tpl.meta.output_schema}; regenerate it"
        )
        checked += 1
    assert checked >= 2


def test_unversioned_prompt_files(tmp_path: Path) -> None:
    _write(tmp_path, "thing.md", "---\nname: thing\nversion: 2\ndescription: d\n---\n# user\nnew\n")
    _write(
        tmp_path, "thing.v1.md", "---\nname: thing\nversion: 1\ndescription: d\n---\n# user\nold\n"
    )
    _write(tmp_path, "README.md", "# not a prompt")
    reg = PromptRegistry(tmp_path)
    assert reg.get("thing").render().messages[0].content == "new"
    assert reg.get("thing", 1).render().messages[0].content == "old"
