"""Provider-friendly activity output shape and semantic validation."""

import json

from assistant.learning.activity_models import parse_spec

TEXT = {"type": "string", "maxLength": 4000}
ITEM = {
    "type": "object",
    "properties": {"id": TEXT, "text": TEXT},
    "required": ["id", "text"],
    "additionalProperties": False,
}
EDGE = {
    "type": "object",
    "properties": {"from": TEXT, "to": TEXT},
    "required": ["from", "to"],
    "additionalProperties": False,
}
ACTIVITY_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {
            "type": "string",
            "enum": [
                "choose",
                "order",
                "predict",
                "spot_mistake",
                "explain",
                "compare",
                "complete_diagram",
                "teach_back",
            ],
        },
        "prompt": {**TEXT, "minLength": 1},
        "solution_json": {**TEXT, "minLength": 1},
        "rubric": {**TEXT, "minLength": 1, "maxLength": 2000},
        "hints": {"type": "array", "items": TEXT, "maxItems": 3},
        "choices": {"type": "array", "items": ITEM, "maxItems": 6},
        "items": {"type": "array", "items": ITEM, "maxItems": 8},
        "nodes": {"type": "array", "items": ITEM, "maxItems": 12},
        "edges": {"type": "array", "items": EDGE, "maxItems": 16},
        "unit": TEXT,
        "source_id": TEXT,
        "location_id": TEXT,
    },
    "additionalProperties": False,
}
ACTIVITY_SCHEMA["required"] = list(ACTIVITY_SCHEMA["properties"])


def decode(data):
    kind = data["kind"]
    spec = {key: data[key] for key in ("kind", "prompt", "rubric", "hints")}
    spec["solution"] = json.loads(data["solution_json"])
    fields = {
        "choose": ["choices"],
        "order": ["items"],
        "predict": ["unit"],
        "complete_diagram": ["nodes", "edges"],
    }.get(kind, [])
    spec.update({key: data[key] for key in fields})
    return parse_spec(spec).model_dump()


def problems(data, inputs):
    errors = []
    if data["kind"] != inputs.get("kind"):
        errors.append("The activity is not in the requested format.")
    if (data["source_id"] or data["location_id"]) and (
        data["source_id"],
        data["location_id"],
    ) not in {tuple(c) for c in inputs.get("citable", [])}:
        errors.append("The activity cites a source location that was not provided.")
    try:
        decoded = decode(data)
        answer = decoded["solution"]
        if (
            isinstance(answer, str)
            and len(answer) > 12
            and answer.casefold() in data["prompt"].casefold()
        ):
            errors.append("The prompt gives away the answer.")
    except (ValueError, TypeError, KeyError):
        errors.append("The activity has an invalid answer or response definition.")
    return errors
