---
name: read.describe_brand
version: 1
stage: read
description: Ask the agent what it understands about the brand's offer (compared to the proposition profile).
input_variables: [brand_name, domain]
output: text
temperature: 0.3
tags: [probe]
---
# user
I'm looking at {{ brand_name }} ({{ domain }}). What exactly do they offer, who is it
for, what makes them different from alternatives, and roughly how is it priced?
