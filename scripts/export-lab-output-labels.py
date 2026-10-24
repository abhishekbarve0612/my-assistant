"""Export prediction labels/units from deterministic labs, without results or owner data.

Run from the project: uv run python scripts/export-lab-output-labels.py
The current catalog API exposes only predictable output keys. This keeps their frontend
labels and units tied to the actual backend until the API supplies that metadata itself.
"""

import json
from pathlib import Path

from assistant.labs.catalog import LABS
from assistant.labs.service import compute


def main() -> None:
    labels = {}
    for found in LABS.values():
        _, result = compute(found, {})
        labels[found.id] = {
            output.key: {"label": output.label, "unit": output.unit}
            for output in result.outputs
            if output.key in found.predictable
        }
    target = Path(__file__).resolve().parents[1] / "web/src/api/labOutputLabels.json"
    target.write_text(json.dumps(labels, indent=2) + "\n")
    print(f"Exported prediction labels and units for {len(labels)} labs.")


if __name__ == "__main__":
    main()
