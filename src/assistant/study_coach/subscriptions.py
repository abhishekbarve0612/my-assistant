"""Track subscription drafts and validate model-supplied details."""

import re

_NEW = re.compile(
    r"(?:please\s+)?(?:add|set up|save|record|start)\s+"
    r"(?:(?:a\s+)?(?:new|fresh)|another)\s+subscription(?:\s+for\b|[.!?]*$)",
    re.I,
)
_COMMAND = re.compile(
    r"(?:please\s+)?(?:add|set up|save|record|start)\s+"
    r"(?:(?:this|that|my|the|a|another)\s+)?(?:(?:new|fresh)\s+)?subscription"
    r"(?:\s+please)?[.!?]*",
    re.I,
)
_URL = re.compile(r"https?://[^\s<>()\]\"']+", re.I)


def starts_subscription(text: str) -> bool:
    return _NEW.match(" ".join(text.split())) is not None


def prefill_subscription_name(action: dict) -> None:
    draft = action.get("draft", {})
    for field in ("name", "provider", "subject"):
        if _COMMAND.fullmatch(" ".join(draft.get(field, "").split())):
            del draft[field]
    provider = draft.get("provider")
    if not provider or draft.get("name"):
        return
    subject = draft.get("subject")
    label = (
        f"{provider} · {subject}"
        if subject and subject.casefold() != provider.casefold()
        else provider
    )
    draft["name"] = label if len(label) <= 120 else provider
    action["name_suggested"] = True


def subscription_history(history: list[dict]) -> list[dict]:
    for index in range(len(history) - 1, -1, -1):
        if any(action.get("starts_new") for action in history[index].get("actions", [])):
            return history[max(0, index - 1):]
    return history


def latest_subscription(history: list[dict]) -> dict | None:
    return next(
        (
            action
            for item in reversed(history)
            if item["role"] == "assistant"
            for action in item.get("actions", [])
            if action["kind"] == "add_subscription"
        ),
        None,
    )


def subscription_ready(action: dict | None) -> bool:
    if not action or not action.get("id"):
        return False
    draft = action.get("draft", {})
    return all(draft.get(field) for field in ("name", "provider", "subject"))


def model_subscription_details(values: dict, owner_text: str) -> dict:
    draft = dict(values)
    if provider := draft.get("provider"):
        owner_words = " ".join(owner_text.casefold().split())
        if " ".join(provider.casefold().split()) not in owner_words:
            draft.pop("provider")
    if draft.get("url"):
        urls = {url.rstrip(".,!?;:") for url in _URL.findall(owner_text)}
        if draft["url"] not in urls:
            draft.pop("url")
    return draft
