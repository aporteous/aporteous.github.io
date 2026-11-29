"""Print the JSON schema of an LLM output model (to paste into its prompt file).

uv run python -m ava_core.schemas.export PropositionProfileData
"""

from __future__ import annotations

import json
import sys

from pydantic import BaseModel

from ava_core.schemas import llm_outputs


def schema_json(model_name: str) -> str:
    model = getattr(llm_outputs, model_name)
    if not (isinstance(model, type) and issubclass(model, BaseModel)):
        raise SystemExit(f"{model_name} is not a pydantic model in ava_core.schemas.llm_outputs")
    return json.dumps(model.model_json_schema(), indent=2, ensure_ascii=False)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print(schema_json(sys.argv[1]))
