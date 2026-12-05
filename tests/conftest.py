import os
import pytest


@pytest.fixture(autouse=True)
def _isolate_groq_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent ordinary tests from using local .env GROQ_API_KEY unless explicitly opted in."""
    if os.getenv("NETTWIN_LIVE_GROQ") != "1":
        monkeypatch.setenv("GROQ_API_KEY", "")
