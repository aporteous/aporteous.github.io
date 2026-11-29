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
        "build.extract_proposition",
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
