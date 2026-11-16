"""Bounded structured assistant suggestions over supplied block identities."""


def obj(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def text(n):
    return {"type": "string", "maxLength": n}


PATCH = obj(
    {
        "id": text(40),
        "block_id": text(32),
        "start": {"type": "integer", "minimum": 0},
        "end": {"type": "integer", "minimum": 0},
        "quote": text(12000),
        "replacement": text(12000),
        "explanation": text(1000),
        "code_change": {"type": "boolean"},
        "block_type": {
            "type": "string",
            "enum": ["keep", "paragraph", "heading1", "heading2", "heading3"],
        },
        "after_block_id": text(32),
        "source_ids": {"type": "array", "items": text(128), "maxItems": 6},
    }
)
SCHEMA = obj(
    {
        "summary": text(2000),
        "coverage": text(2000),
        "patches": {"type": "array", "items": PATCH, "maxItems": 20},
    }
)
