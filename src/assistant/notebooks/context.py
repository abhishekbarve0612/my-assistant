"""Bounded text context for notebook assistance: image bytes never enter prompts."""

from assistant.core.contracts import DomainError


def writing_context(document, command):
    blocks = []

    def visit(node):
        if node["type"] in {"paragraph", "heading", "codeBlock", "detailsSummary"}:
            text = "".join(
                c.get("text", "\n" if c["type"] == "hardBreak" else "")
                for c in node.get("content", [])
            )
            blocks.append(
                {"block_id": node["attrs"]["block_id"], "kind": node["type"], "text": text}
            )
        for child in node.get("content", []):
            visit(child)

    visit(document["content"])
    selection = command.get("selection")
    if command["scope"] == "selection":
        if not selection or not isinstance(selection.get("block_ids"), list):
            raise DomainError("invalid", "Select a passage first.")
        blocks = [b for b in blocks if b["block_id"] in selection["block_ids"]]
        if not blocks:
            raise DomainError("invalid", "That selected passage is no longer present.")
        if len(blocks) != 1:
            raise DomainError("invalid", "Select a passage within one text block.")
        start, end = selection.get("start"), selection.get("end")
        if (
            type(start) is not int
            or type(end) is not int
            or not 0 <= start < end <= len(blocks[0]["text"])
            or blocks[0]["text"][start:end] != selection.get("quote")
        ):
            raise DomainError("invalid", "The selected passage changed.")
    if sum(len(b["text"]) for b in blocks) > 40000:
        raise DomainError("too_large", "Choose a smaller passage for assistance.")
    return {
        "title": document["title"],
        "blocks": blocks,
        "scope": command["scope"],
        "selection": selection,
        "action": command["action"],
        "instruction": command.get("instruction", ""),
    }
