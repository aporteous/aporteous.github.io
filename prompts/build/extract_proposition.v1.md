---
name: build.extract_proposition
version: 1
stage: build
description: Extract the brand's customer proposition from its own crawled pages (ground truth for Read).
input_variables: [brand_name, domain, pages]
output: json
temperature: 0
tags: [extract]
---
# system
You are a meticulous product marketing analyst. You extract a company's customer
proposition strictly from the source text provided. Do not use outside knowledge.
If something is not stated, leave it out rather than guessing.

# user
Company: {{ brand_name }} ({{ domain }})

Source pages:
{% for p in pages %}
=== {{ p.url }} — {{ p.title or "untitled" }}
{{ p.text }}
{% endfor %}

Return a single JSON object matching schema `ExtractedProposition`:
{
  "summary": "one or two sentences: what they sell, to whom, and why it's better",
  "category": "the product/service category in plain words",
  "value_propositions": ["customer-facing benefit claims"],
  "target_segments": ["who it is for"],
  "differentiators": ["what sets it apart from alternatives"],
  "proof_points": ["evidence: numbers, awards, customers, certifications"],
  "pricing": {"model": "...", "from": "...", "free_trial": "..."},
  "primary_actions": ["what a customer does next: buy, book a demo, get a quote, ..."]
}
