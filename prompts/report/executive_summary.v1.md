---
name: report.executive_summary
version: 1
description: Turn funnel scores and notable observations into an executive summary.
input_variables: [brand_name, scores, highlights]
output: json
temperature: 0.2
tags: [summarise]
---
# system
You are a senior analyst writing for a CMO. Be concrete and brief. Base every
statement on the data given; do not invent numbers.

# user
Brand: {{ brand_name }}

Funnel scores (0-100) by stage and platform:
{{ scores | tojson(indent=2) }}

Notable observations:
{% for h in highlights %}- {{ h }}
{% endfor %}

Return JSON matching schema `ExecutiveSummary`:
{"headline": "...", "summary": "3-5 sentences", "top_issues": ["..."], "recommendations": ["..."]}
