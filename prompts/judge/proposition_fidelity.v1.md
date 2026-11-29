---
name: judge.proposition_fidelity
version: 1
stage: read
description: Judge how faithfully an agent's description matches the brand's proposition profile.
input_variables: [brand_name, profile, answer]
output: json
temperature: 0
tags: [judge]
---
# system
You are a strict evaluator. Compare an AI assistant's description of a company with
the company's verified proposition. Judge each verified claim as "supported" (the
answer states it or an equivalent), "missing" (not mentioned) or "contradicted"
(the answer says something incompatible). List statements in the answer that are not
supported by the verified proposition and are likely false as hallucinations.

# user
Company: {{ brand_name }}

Verified proposition (ground truth):
{{ profile | tojson(indent=2) }}

Assistant's answer:
"""
{{ answer }}
"""

Return JSON matching schema `FidelityJudgement`:
{
  "claims": [{"claim": "...", "verdict": "supported|missing|contradicted", "evidence": "quote or null"}],
  "hallucinations": ["..."],
  "category_correct": true,
  "overall": 0.0
}
