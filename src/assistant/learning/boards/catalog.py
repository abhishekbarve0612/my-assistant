"""Authored board scenes; labels are rendered as text, never markup."""

from copy import deepcopy

SCENES = {
    "request-path": {
        "title": "Follow a web request",
        "nodes": [
            {"id": "browser", "label": "Browser", "x": 160, "y": 150},
            {"id": "server", "label": "Application server", "x": 510, "y": 350},
            {"id": "database", "label": "Database", "x": 840, "y": 540},
        ],
        "edges": [
            {"id": "request", "from_id": "browser", "to_id": "server", "label": "request"},
            {"id": "query", "from_id": "server", "to_id": "database", "label": "query"},
        ],
        "steps": [
            {"caption": "The browser starts a request.", "visible": ["browser"]},
            {
                "caption": "The application receives it and decides what work is needed.",
                "visible": ["browser", "server", "request"],
            },
            {
                "caption": (
                    "For stored records, the application queries a database. "
                    "This is one common arrangement, not every web request."
                ),
                "visible": ["browser", "server", "database", "request", "query"],
            },
        ],
    },
}


def fixture(name):
    return deepcopy(SCENES.get(name))
