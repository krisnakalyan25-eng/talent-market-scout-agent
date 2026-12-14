import os

os.environ.update(PYTHON_DOTENV_DISABLED="1", GOOGLE_API_KEY="offline",
                  GEMINI_MODEL="gemini-2.5-flash", ADZUNA_APP_ID="offline",
                  ADZUNA_APP_KEY="offline", LANGSMITH_TRACING="false",
                  LANGCHAIN_TRACING_V2="false")

import pytest


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Offline test attempted network access")
    monkeypatch.setattr("socket.socket.connect", blocked)