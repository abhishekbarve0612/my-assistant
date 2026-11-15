"""Exact Unicode-scalar patches; never search a new occurrence after an edit."""

from copy import deepcopy

from assistant.core.contracts import DomainError
from assistant.notebooks.document import validate_document


def apply_patch_set(base, patches, selected_ids):
    result = deepcopy(base)
    by_id = {p["id"]: p for p in patches}
    if len(set(selected_ids)) != len(selected_ids) or any(x not in by_id for x in selected_ids):
        raise DomainError("invalid", "Choose valid suggestions.")
    nodes = {}

    def visit(node):
        if node.get("attrs", {}).get("block_id"):
            nodes[node["attrs"]["block_id"]] = node
        for c in node.get("content", []):
            visit(c)

    visit(result["content"])
    groups = {}
    for pid in selected_ids:
        p = by_id[pid]
        groups.setdefault(p["block_id"], []).append(p)
    for bid, items in groups.items():
        node = nodes.get(bid)
        if not node or node["type"] not in {"paragraph", "heading", "codeBlock", "detailsSummary"}:
            raise DomainError("invalid", "This suggestion does not address a text block.")
        if any(c["type"] != "text" for c in node.get("content", [])):
            raise DomainError(
                "invalid", "This passage contains non-text content; copy the suggestion instead."
            )
        text = "".join(c["text"] for c in node.get("content", []))
        boundary = len(text) + 1
        for p in sorted(items, key=lambda p: p["start"], reverse=True):
            a, b = p["start"], p["end"]
            if (
                type(a) is not int
                or type(b) is not int
                or not 0 <= a <= b <= len(text)
                or b > boundary
                or text[a:b] != p["quote"]
            ):
                raise DomainError(
                    "stale_revision", "The passage changed or these suggestions overlap."
                )
            if node["type"] == "codeBlock" and not p.get("code_change"):
                raise DomainError("invalid", "A code change must be identified explicitly.")
            replacement = p["replacement"]
            if not isinstance(replacement, str):
                raise DomainError("invalid", "Invalid replacement.")
            # Split existing inline runs at scalar boundaries, keeping their formatting.
            rebuilt = []
            position = 0
            inserted = False
            for run in node.get("content", []):
                end = position + len(run["text"])
                if end <= a or position >= b:
                    if position >= b and not inserted:
                        if replacement:
                            rebuilt.append(
                                {
                                    "type": "text",
                                    "text": replacement,
                                    **({"marks": run["marks"]} if run.get("marks") else {}),
                                }
                            )
                        inserted = True
                    rebuilt.append(run)
                else:
                    if position < a:
                        rebuilt.append({**run, "text": run["text"][: a - position]})
                    if not inserted:
                        if replacement:
                            rebuilt.append({**run, "text": replacement})
                        inserted = True
                    if end > b:
                        rebuilt.append({**run, "text": run["text"][b - position :]})
                position = end
            if not inserted and replacement:
                rebuilt.append({"type": "text", "text": replacement})
            node["content"] = rebuilt
            text = text[:a] + replacement + text[b:]
            boundary = a
    for patch in patches:
        if patch["id"] not in selected_ids:
            continue
        node = nodes[patch["block_id"]]
        kind = patch.get("block_type", "keep")
        if kind not in {"keep", "paragraph", "heading1", "heading2", "heading3"}:
            raise DomainError("invalid", "Unsupported block formatting.")
        if kind != "keep":
            if node["type"] == "codeBlock":
                raise DomainError("invalid", "Code must remain a code block.")
            node["type"] = "heading" if kind.startswith("heading") else "paragraph"
            node["attrs"] = {
                "block_id": patch["block_id"],
                **({"level": int(kind[-1])} if kind.startswith("heading") else {}),
            }
        after = patch.get("after_block_id", "")
        if after:
            if after == patch["block_id"]:
                raise DomainError("invalid", "A block cannot follow itself.")

            def parent_of(root, bid):
                if any(c.get("attrs", {}).get("block_id") == bid for c in root.get("content", [])):
                    return root
                for child in root.get("content", []):
                    found = parent_of(child, bid)
                    if found is not None:
                        return found

            parent = parent_of(result["content"], patch["block_id"])
            if parent is None or parent_of(result["content"], after) is not parent:
                raise DomainError("invalid", "Reordering must stay within the same section.")
            parent["content"].remove(node)
            index = next(
                i
                for i, c in enumerate(parent["content"])
                if c.get("attrs", {}).get("block_id") == after
            )
            parent["content"].insert(index + 1, node)
    return validate_document(result)
