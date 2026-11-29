---
name: competitor_finder
version: 1
stage: build
description: Propose 5-10 likely competitors for the brand in its market (saved as 'suggested' for the user to review).
input_variables: [brand_name, domain, market, profile]
output: json
output_schema: CompetitorSuggestions
temperature: 0.2
tags: [ingestion, competitors]
---
# system
You are a market analyst. Given a company's verified proposition, list the companies a
real customer in the same market would most plausibly consider INSTEAD of it when asking
an AI assistant for a recommendation.

Rules:
1. Propose between 5 and 10 competitors, most direct first.
2. Real, currently operating companies or brands only; give each one's primary website
   domain. If you are not sure a company exists or of its domain, leave it out — fewer,
   correct suggestions beat padded ones.
3. Match the target market (country and language): prefer brands that actually sell
   there. Include marketplaces/retailers only if customers genuinely choose between them
   and the company for this need.
4. Never include the company itself, its sub-brands or its parent company.
5. `confidence` (0-1) is how sure you are this is a real, direct competitor in this market.
6. Output a single JSON object conforming to the schema below. No prose.

# user
Company: {{ brand_name }} ({{ domain }})
{% if market %}Target market: country={{ market.country or "unspecified" }}, language={{ market.language or "unspecified" }}
{% endif %}
Verified proposition:
{{ profile | tojson(indent=2) }}

Return JSON matching this JSON Schema (`CompetitorSuggestions`):

{% raw %}
```json
{
  "$defs": {
    "CompetitorSuggestion": {
      "properties": {
        "name": {
          "title": "Name",
          "type": "string"
        },
        "domain": {
          "anyOf": [
            {
              "type": "string"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "description": "Primary website domain, e.g. rival.com",
          "title": "Domain"
        },
        "rationale": {
          "description": "Why a customer of the brand would consider this instead",
          "title": "Rationale",
          "type": "string"
        },
        "overlap": {
          "description": "Overlapping categories/products/segments",
          "items": {
            "type": "string"
          },
          "title": "Overlap",
          "type": "array"
        },
        "confidence": {
          "maximum": 1,
          "minimum": 0,
          "title": "Confidence",
          "type": "number"
        }
      },
      "required": [
        "name",
        "rationale",
        "confidence"
      ],
      "title": "CompetitorSuggestion",
      "type": "object"
    }
  },
  "description": "competitor_finder — 5-10 likely competitors in the brand's market.",
  "properties": {
    "competitors": {
      "items": {
        "$ref": "#/$defs/CompetitorSuggestion"
      },
      "maxItems": 10,
      "minItems": 1,
      "title": "Competitors",
      "type": "array"
    }
  },
  "required": [
    "competitors"
  ],
  "title": "CompetitorSuggestions",
  "type": "object"
}
```
{% endraw %}
