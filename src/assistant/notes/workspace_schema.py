"""Small, validated editorial choices for the dedicated Notes workspace."""

from assistant.notes.spec import _list, _object, _text

BRIEF = _object(
    {
        "title": _text(200),
        "summary": _text(800),
        "prerequisites": _list(_text(200), 6),
        "gaps": _list(_text(400), 6),
        "approaches": _list(
            _object(
                {
                    "id": _text(40),
                    "label": _text(120),
                    "reason": _text(500),
                    "outline": _list(_text(200), 8, 1),
                }
            ),
            3,
            1,
        ),
        "recommended_approach": _text(40),
        "questions": _list(
            _object(
                {
                    "id": _text(40),
                    "question": _text(300),
                    "reason": _text(400),
                    "recommendation": _text(500),
                    "options": _list(_text(200), 4),
                }
            ),
            3,
        ),
    }
)


def problems(data: dict, inputs: dict) -> list[str]:
    issues = []
    ids = [a["id"] for a in data["approaches"]]
    if len(set(ids)) != len(ids) or data["recommended_approach"] not in ids:
        issues.append("approach IDs must be unique and the recommendation must name one")
    questions = [q["id"] for q in data["questions"]]
    if len(set(questions)) != len(questions):
        issues.append("question IDs must be unique")
    return issues
