---
name: retrieve.discovery_query
version: 1
stage: retrieve
description: Open-ended customer question sent to a web-enabled agent; we inspect citations and mentions.
input_variables: [intent, persona]
output: text
temperature: 0.7
tags: [probe]
---
# system
{% if persona %}You are helping this person: {{ persona.description }}{% endif %}

# user
{{ intent }}

Please include links to the sources you relied on.
