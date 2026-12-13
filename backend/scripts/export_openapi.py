"""Export FastAPI OpenAPI schema to JSON for frontend TypeScript generation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PATHS = (
    BACKEND_ROOT / "apps" / "api",
    BACKEND_ROOT / "packages" / "optimizer" / "src",
    BACKEND_ROOT / "packages" / "forecast" / "src",
    BACKEND_ROOT / "packages" / "simulator" / "src",
)

for path in PATHS:
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.main import create_app  # noqa: E402


def main() -> None:
    output_path = BACKEND_ROOT / "docs" / "openapi.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    schema = create_app().openapi()
    output_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    print(f"Exported OpenAPI schema to {output_path}")


if __name__ == "__main__":
    main()
