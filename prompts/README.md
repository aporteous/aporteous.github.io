# Prompts

Versioned prompt templates. Loaded by `ava_core.prompts.PromptRegistry`.

## Rules

- Two file layouts are accepted:
  - `<group>/<name>.v<N>.md`: a pinned version. The `version` in the front-matter must equal `N`.
  - `<name>.md`, e.g. `proposition_extractor.md` and `competitor_finder.md`: the current version of a prompt. Its front-matter `version` is authoritative.
- **Never edit a version that has been used.** For a pinned prompt, copy it to `v<N+1>` and edit the copy. For an unversioned prompt, first archive the current file as `<name>.v<N>.md`, then edit `<name>.md` and bump its `version`. Every `LLMCall` and `Observation` records `(name, version)`, so old results stay reproducible.
- Front-matter keys (validated by `PromptMeta`, unknown keys rejected):

  | key | required | notes |
  |---|---|---|
  | `name` | yes | dotted id, e.g. `shortlist.consideration_set` |
  | `version` | yes | integer ≥ 1 |
  | `stage` | no | one of `build retrieve read shortlist select act` |
  | `description` | yes | one line |
  | `input_variables` | no | variables the body requires; rendering fails if missing |
  | `output` | no | `json` (sets JSON response mode) or `text` |
  | `temperature`, `max_tokens` | no | defaults passed to LiteLLM |
  | `output_schema` | no | the pydantic model in `ava_core/schemas/llm_outputs.py` that the output must satisfy. When this is set, the body must contain that model's JSON schema in a fenced `json` block. A test checks that the two are identical. Regenerate the block with `uv run python -m ava_core.schemas.export <Model>`. |
  | `tags` | no | free-form |

- Body is Jinja2 (`StrictUndefined`) with a `# system` and a `# user` section.
- A JSON-output prompt must name the schema it satisfies (`output_schema`, or the model name in the body) and include the shape inline. Wrap any embedded JSON schema in `{% raw %}…{% endraw %}`.
- **Probe** prompts (sent to the agents under test) must read like a real customer — never mention the brand under test unless the intent is branded, and never reveal that this is a measurement.
- `make test` renders every prompt with dummy values, so a broken template fails CI.
