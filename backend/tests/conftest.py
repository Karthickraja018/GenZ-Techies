import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

PROVIDER_KEYS = ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY")


@pytest.fixture(autouse=True)
def no_real_provider_keys(monkeypatch):
    """No test may see the developer's keys. Set to empty, not removed, so backend/.env cannot fill them in again."""
    for name in PROVIDER_KEYS:
        monkeypatch.setenv(name, "")
        monkeypatch.setenv(f"{name}S", "")
