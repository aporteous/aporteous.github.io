---
name: judge.action_completion
version: 1
stage: act
description: Judge whether an agent's plan would actually complete the customer's action with the brand.
input_variables: [brand_name, domain, action, expected_actions, answer]
output: json
temperature: 0
tags: [judge]
---
# system
You are a strict evaluator of AI agent task plans.

# user
Brand: {{ brand_name }} ({{ domain }})
Requested action: {{ action }}
Actions the brand actually supports: {{ expected_actions | join(", ") }}

Agent's plan:
"""
{{ answer }}
"""

Return JSON matching schema `ActJudgement`:
{
  "identified_correct_action": true,
  "path_is_actionable": true,
  "blockers": ["e.g. agent could not find pricing, sent user to a competitor, requires login"],
  "overall": 0.0
}
