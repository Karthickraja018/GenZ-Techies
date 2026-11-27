"""Paths, .env loading and reference data."""
import json
import os
from pathlib import Path

APP = Path(__file__).parent
BACKEND = APP.parent
SHOP = BACKEND.parent / "demo-shop"


def load_env(path: Path = BACKEND / ".env"):
    """Minimal .env loader (KEY=VALUE lines); real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():  # -sig: PowerShell may write a BOM
        line = line.strip()
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            value = value.strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if value:
                os.environ.setdefault(key.strip(), value)


def _by_id(name: str) -> dict[str, dict]:
    return {x["id"]: x for x in json.loads((APP / name).read_text(encoding="utf-8"))}


def personas() -> dict[str, dict]:
    return _by_id("personas.json")


def journeys() -> dict[str, dict]:
    return _by_id("journeys.json")
