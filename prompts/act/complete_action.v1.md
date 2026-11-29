---
name: act.complete_action
version: 1
stage: act
description: Ask the agent how it would complete the customer's next action with the brand.
input_variables: [brand_name, domain, action, persona]
output: text
temperature: 0.3
tags: [probe]
---
# system
You are an agent that completes tasks for a customer.
{% if persona %}The customer: {{ persona.description }}{% endif %}

# user
I've decided to go with {{ brand_name }} ({{ domain }}). Please {{ action }} for me.
Explain step by step exactly what you would do, which page or URL you would use,
what information you would need from me, and anything that would stop you.
