"""Export prediction labels/units from deterministic labs, without results or owner data.

Run from the project: uv run python scripts/export-lab-output-labels.py
The export supports recorded demos and older servers; catalogue metadata is authoritative.
"""

import json
from pathlib import Path

from assistant.labs.catalog import LABS


def main() -> None:
    labels = {}
    for found in LABS.values():
        labels[found.id] = {
            key: {"label": metadata["label"], "unit": metadata["unit"]}
            for key, metadata in found.describe()["outputs"].items()
            if key in found.predictable
        }
    target = Path(__file__).resolve().parents[1] / "web/src/api/labOutputLabels.json"
    target.write_text(json.dumps(labels, indent=2) + "\n")
    print(f"Exported prediction labels and units for {len(labels)} labs.")


if __name__ == "__main__":
    main()
