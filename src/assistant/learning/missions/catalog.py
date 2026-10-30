"""Versioned authored content. Structural validation is separate from content review."""

from pathlib import Path

from assistant.learning.missions.models import MissionSpec

CONTENT = Path(__file__).parent / "content"
CATALOG_IDS = ("service-investigation", "design-under-constraints", "challenge-the-explanation")


def fixture(catalog_id):
    if catalog_id not in CATALOG_IDS:
        return None
    return MissionSpec.model_validate_json((CONTENT / f"{catalog_id}-v1.json").read_text())


def public(spec):
    return {
        "catalog_id": spec.catalog_id,
        "version": spec.version,
        "title": spec.title,
        "summary": spec.summary,
        "topic_tags": spec.topic_tags,
        "checkpoint_count": len(spec.checkpoints),
        "flawed_answer_exercise": spec.flawed_answer_exercise,
        "fictional": True,
    }


def catalog():
    return {"items": [public(fixture(key)) for key in CATALOG_IDS]}
