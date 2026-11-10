"""The drill's two model contracts: the question set and the marking of one answer."""

from __future__ import annotations


def _object(properties: dict) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _text(limit: int, minimum: int = 1) -> dict:
    return {"type": "string", "minLength": minimum, "maxLength": limit}


SET_SCHEMA = _object(
    {
        "questions": {
            "type": "array",
            "minItems": 1,
            "maxItems": 12,
            "items": _object(
                {
                    "question": _text(300),
                    "key_points": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 4,
                        "items": _text(200),
                    },
                    # Which numbered passage the question is about.
                    "passage": {"type": "integer", "minimum": 0, "maximum": 11},
                    # Words copied from that passage that support the answer.
                    "quote": _text(400),
                }
            ),
        }
    }
)

GRADE_SCHEMA = _object(
    {
        "result": {"type": "string", "enum": ["correct", "partly", "wrong"]},
        "feedback": _text(500),
        "missed": {"type": "array", "maxItems": 3, "items": _text(200)},
    }
)


def _squash(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def set_problems(data: dict, inputs: dict) -> list[str]:
    """Every question is about a passage that was given, and its quote is that passage's words.
    inputs: {passages: [text, ...]}"""
    passages = [_squash(p) for p in inputs["passages"]]
    problems: list[str] = []
    seen: set[str] = set()
    for i, item in enumerate(data["questions"]):
        index = item["passage"]
        if index >= len(passages):
            problems.append(f"questions[{i}] is about a passage that was not given")
        elif _squash(item["quote"]) not in passages[index]:
            problems.append(f"questions[{i}] quote is not in passage {index}")
        key = _squash(item["question"])
        if key in seen:
            problems.append(f"questions[{i}] repeats an earlier question")
        seen.add(key)
    return problems


def grade_problems(data: dict, inputs: dict) -> list[str]:
    problems: list[str] = []
    if data["result"] == "correct" and data["missed"]:
        problems.append("a correct answer lists missed points")
    if data["result"] != "correct" and not data["missed"]:
        problems.append(f"a {data['result']} answer must list what was missed")
    return problems
