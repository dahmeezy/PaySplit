"""Write the OpenAPI specification to docs/openapi.json.

Usage:
    uv run python scripts/export_openapi.py
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.main import app  # noqa: E402

LIVE_URL = "https://api-production-a2bd3dac.up.railway.app"

spec = app.openapi()
spec["servers"] = [
    {"url": LIVE_URL, "description": "Live (Railway)"},
    {"url": "http://127.0.0.1:8000", "description": "Local"},
]
out = pathlib.Path(__file__).resolve().parent.parent / "docs" / "openapi.json"
out.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
print(f"wrote {out} ({len(spec['paths'])} paths)")
