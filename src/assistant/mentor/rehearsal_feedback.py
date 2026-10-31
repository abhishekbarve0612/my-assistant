"""Strict output and exact owner-quote validation for optional simulation feedback."""


def text(limit, minimum=0):
    return {"type": "string", "minLength": minimum, "maxLength": limit}


SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["ready", "unavailable"]},
        "message_id": text(128),
        "quote": text(800),
        "observation": text(1200),
        "alternative": text(1000),
        "experiment": text(800),
        "reason": text(600),
    },
    "additionalProperties": False,
}
SCHEMA["required"] = list(SCHEMA["properties"])


def problems(data, inputs):
    errors = []
    if data["status"] == "ready":
        original = inputs.get("messages", {}).get(data["message_id"], "")
        if not data["quote"].strip() or data["quote"] not in original:
            errors.append("Quote an exact passage from the selected actual owner message.")
        if not data["observation"].strip():
            errors.append("A grounded feedback observation is required.")
    elif not data["reason"].strip():
        errors.append("Explain why feedback is unavailable.")
    if inputs.get("support_mode") == "listen" and (data["alternative"] or data["experiment"]):
        errors.append("Listening mode must not supply alternatives or an action plan.")
    return errors
