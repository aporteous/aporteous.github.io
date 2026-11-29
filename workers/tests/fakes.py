"""Stand-ins for LLM providers in tests. Never call real providers from tests."""

from __future__ import annotations

import hashlib
import json
import math
import re
from types import SimpleNamespace
from typing import Any

BOGUS_URL = "https://made-up.example/not-crawled"
UNFINDABLE_QUOTE = "this sentence appears on no page at all"


def _response(content: str, cost: float = 0.002) -> SimpleNamespace:
    return SimpleNamespace(
        id="fake",
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, annotations=None))],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50),
        _hidden_params={"response_cost": cost},
    )


def parse_evidence(prompt: str) -> list[dict[str, str]]:
    items = []
    for block in prompt.split("=== Evidence")[1:]:
        url = re.search(r"^URL: (\S+)$", block, re.M)
        ptype = re.search(r"^Page type: (\S+)$", block, re.M)
        heading = re.search(r"^Section: (.*)$", block, re.M)
        body = block.split("\n", 1)[1]
        body = re.sub(r"^(URL|Page type|Section): .*$", "", body, flags=re.M).strip()
        body = body.split("Return the PropositionProfile")[0].strip()
        items.append(
            {
                "url": url.group(1) if url else "",
                "page_type": ptype.group(1) if ptype else "",
                "heading": heading.group(1) if heading else "",
                "text": body,
            }
        )
    return items


def _fact_from(items: list[dict[str, str]], page_type: str, value: str) -> dict[str, Any] | None:
    for item in items:
        if item["page_type"] == page_type and not item["heading"].startswith("Structured data"):
            words = item["text"].split()
            return {"value": value, "source_urls": [item["url"]], "quote": " ".join(words[:8])}
    return None


def fake_profile(prompt: str) -> dict[str, Any]:
    """A profile citing the real evidence URLs, plus one bogus URL and one unfindable quote."""
    items = parse_evidence(prompt)
    home = next(i for i in items if i["page_type"] == "home")
    name = re.search(r"^Company: (.*)$", prompt, re.M)
    site_name = "Northwind Coffee" if "Northwind" in prompt else "Brightside Bikes"
    profile: dict[str, Any] = {
        "brand_name": {"value": site_name, "source_urls": [home["url"]]},
        "summary": {
            "value": f"{site_name} summary",
            "source_urls": [home["url"]],
            "quote": " ".join(home["text"].split()[:8]),
        },
        "category": {"value": "retail", "source_urls": [home["url"]]},
        "value_propositions": [
            {"value": "Made-up claim", "source_urls": [BOGUS_URL]},
            {"value": "Paraphrased claim", "source_urls": [home["url"]], "quote": UNFINDABLE_QUOTE},
        ],
        "primary_actions": [{"value": "buy online", "source_urls": [home["url"] + "/"]}],
        "gaps": ["No loyalty scheme found"] if site_name.startswith("Bright") else [],
        "_prompt_company": name.group(1) if name else None,
    }
    for ptype, field in (("delivery", "delivery"), ("returns", "returns"), ("pricing", "pricing")):
        fact = _fact_from(items, ptype, f"{ptype} terms")
        if fact:
            profile[field] = [fact]
    profile.pop("_prompt_company")
    return profile


COMPETITORS = [
    {
        "name": "Northwind Coffee",
        "domain": "northwind.example",
        "rationale": "self",
        "confidence": 1,
    },
    {"name": "Rival Roasters", "domain": "rival.example", "rationale": "r", "confidence": 0.9},
    {"name": "Bean Box", "domain": "beanbox.example", "rationale": "r", "confidence": 0.8},
    {"name": "Origin Coffee", "domain": "origin.example", "rationale": "r", "confidence": 0.8},
    {"name": "Grind", "domain": "grind.example", "rationale": "r", "confidence": 0.7},
    {"name": "Pact Coffee", "domain": "www.pact.example", "rationale": "r", "confidence": 0.7},
    {"name": "rival roasters", "domain": None, "rationale": "dup", "confidence": 0.5},
]


def fake_completion(model: str, messages: list[dict[str, str]], **_: Any) -> SimpleNamespace:
    text = "\n".join(m["content"] for m in messages)
    if "PropositionProfileData" in text:
        return _response(json.dumps(fake_profile(text)))
    if "CompetitorSuggestions" in text:
        return _response(json.dumps({"competitors": COMPETITORS}))
    raise AssertionError(f"unexpected prompt in test: {text[:200]}")


def fake_vector(text: str, dim: int = 1536) -> list[float]:
    seed = hashlib.sha256(text.encode()).digest()
    raw = [((seed[i % 32] + i * 31) % 255) / 255 - 0.5 for i in range(dim)]
    norm = math.sqrt(sum(x * x for x in raw)) or 1.0
    return [x / norm for x in raw]


def fake_embedding(model: str, input: list[str], **_: Any) -> SimpleNamespace:
    return SimpleNamespace(
        data=[{"embedding": fake_vector(t)} for t in input],
        usage=SimpleNamespace(prompt_tokens=10 * len(input)),
    )
