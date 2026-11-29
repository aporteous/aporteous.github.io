---
name: proposition_extractor
version: 1
stage: build
description: Extract the brand's customer proposition from crawled evidence as a PropositionProfile; every fact cites its page URL.
input_variables: [brand_name, root_url, market, evidence]
output: json
output_schema: PropositionProfileData
temperature: 0
tags: [extract, ingestion]
---
# system
You are a meticulous product-marketing analyst building a fact sheet of a company's
customer proposition. You work ONLY from the evidence pages provided — never from
prior knowledge of the company. A downstream system compares what AI assistants say
about this company against your output, so accuracy matters more than completeness.

Rules:
1. Every fact MUST cite at least one `source_urls` entry, copied exactly from the
   `URL:` line of the evidence item that states it. Never cite a URL that is not in the
   evidence. If you cannot cite it, leave it out.
2. Add a short verbatim `quote` (max ~25 words) from the cited page that supports the fact.
3. State facts plainly and specifically (prices with currency, delivery times, return
   windows, loyalty mechanics). No marketing fluff, no inference beyond the text.
4. Prefer facts relevant to the target market{% if market %} ({{ market.country or "any country" }}, {{ market.language or "any language" }}){% endif %}.
   If the evidence shows different terms for different markets, keep only the target market's.
5. Use `gaps` for things a customer would expect to find but the evidence does not state
   (e.g. "No returns window stated", "No delivery costs found").
6. Output a single JSON object conforming to the schema below. No prose.

# user
Company: {{ brand_name }}
Website: {{ root_url }}
{% if market %}Target market: country={{ market.country or "unspecified" }}, language={{ market.language or "unspecified" }}
{% endif %}
Evidence ({{ evidence | length }} excerpts from the company's own site):
{% for e in evidence %}
=== Evidence {{ loop.index }}
URL: {{ e.url }}
Page type: {{ e.page_type }}{% if e.heading %}
Section: {{ e.heading }}{% endif %}
{{ e.text }}
{% endfor %}

Return the PropositionProfile as JSON matching this JSON Schema (`PropositionProfileData`):

{% raw %}
```json
{
  "$defs": {
    "CitedFact": {
      "description": "One fact about the brand, with the page URL(s) it came from.",
      "properties": {
        "value": {
          "description": "The fact, stated plainly in the site's language",
          "title": "Value",
          "type": "string"
        },
        "source_urls": {
          "description": "URL(s) of the evidence pages that state this fact",
          "items": {
            "type": "string"
          },
          "minItems": 1,
          "title": "Source Urls",
          "type": "array"
        },
        "quote": {
          "anyOf": [
            {
              "type": "string"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "description": "Short verbatim snippet from the cited page supporting the fact",
          "title": "Quote"
        }
      },
      "required": [
        "value",
        "source_urls"
      ],
      "title": "CitedFact",
      "type": "object"
    }
  },
  "description": "proposition_extractor — the brand's customer proposition, every fact cited.\n\nThis is the canonical PropositionProfile shape (stored in proposition_profiles.data).\nThe JSON schema embedded in prompts/proposition_extractor.md must equal\n`PropositionProfileData.model_json_schema()` (enforced by a test).",
  "properties": {
    "brand_name": {
      "anyOf": [
        {
          "$ref": "#/$defs/CitedFact"
        },
        {
          "type": "null"
        }
      ],
      "default": null
    },
    "summary": {
      "anyOf": [
        {
          "$ref": "#/$defs/CitedFact"
        },
        {
          "type": "null"
        }
      ],
      "default": null,
      "description": "What they sell, to whom, and why it's better (1-2 sentences)"
    },
    "category": {
      "anyOf": [
        {
          "$ref": "#/$defs/CitedFact"
        },
        {
          "type": "null"
        }
      ],
      "default": null
    },
    "value_propositions": {
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Value Propositions",
      "type": "array"
    },
    "target_segments": {
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Target Segments",
      "type": "array"
    },
    "differentiators": {
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Differentiators",
      "type": "array"
    },
    "products_and_services": {
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Products And Services",
      "type": "array"
    },
    "pricing": {
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Pricing",
      "type": "array"
    },
    "delivery": {
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Delivery",
      "type": "array"
    },
    "returns": {
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Returns",
      "type": "array"
    },
    "loyalty": {
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Loyalty",
      "type": "array"
    },
    "locations": {
      "description": "Stores, service areas, markets served",
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Locations",
      "type": "array"
    },
    "proof_points": {
      "description": "Ratings, reviews, awards, certifications, customer counts",
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Proof Points",
      "type": "array"
    },
    "primary_actions": {
      "description": "What a customer does next: buy, subscribe, book, ...",
      "items": {
        "$ref": "#/$defs/CitedFact"
      },
      "title": "Primary Actions",
      "type": "array"
    },
    "gaps": {
      "description": "Things a customer would expect to find but the evidence does not state",
      "items": {
        "type": "string"
      },
      "title": "Gaps",
      "type": "array"
    }
  },
  "title": "PropositionProfileData",
  "type": "object"
}
```
{% endraw %}
