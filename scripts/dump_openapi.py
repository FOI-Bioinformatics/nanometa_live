"""Write the API's OpenAPI schema to docs/api/openapi-v1.json.

The schema is built on mock backend objects: no hub thread is started and no
results directory is read. Run this after changing a route or a response
model, review the difference and commit the file with the change; the test in
tests/test_api_openapi_snapshot.py fails while the two disagree.
"""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "api" / "openapi-v1.json"


def build_schema() -> dict:
    sys.path.insert(0, str(ROOT))
    from nanometa_live.api.app import create_api

    app = create_api(MagicMock(), MagicMock(), MagicMock())
    return app.openapi()


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(build_schema(), indent=2, sort_keys=True) + "\n")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
