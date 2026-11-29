from ava_core.db import Base

EXPECTED = {
    "brands",
    "pages",
    "proposition_profiles",
    "competitors",
    "personas",
    "intents",
    "platforms",
    "agent_specs",
    "runs",
    "observations",
    "scores",
    "reports",
    "llm_calls",
    "ingestion_jobs",
    "page_chunks",
}


def test_all_entities_mapped() -> None:
    assert set(Base.metadata.tables) == EXPECTED
