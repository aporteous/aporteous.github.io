# Prompts

Versioned prompt templates. Loaded by `ava_core.prompts.PromptRegistry`.

## Rules

- One file per version: `<group>/<short_name>.v<N>.md`. The `version` in the front-matter must match `vN`.
- **Never edit a published version** that has been used in a run — copy it to `v<N+1>` and change that. Runs record `(name, version)` on every `LLMCall` and `Observation`, so old results stay reproducible.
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
  | `tags` | no | free-form |

- Body is Jinja2 (`StrictUndefined`) with a `# system` and a `# user` section.
- JSON-output prompts must name the schema they satisfy (see `ava_core/schemas/llm_outputs.py`) and include the shape inline.
- **Probe** prompts (sent to the agents under test) must read like a real customer — never mention the brand under test unless the intent is branded, and never reveal that this is a measurement.
- `make test` renders every prompt with dummy values, so a broken template fails CI.
