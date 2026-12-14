import os

os.environ.update(PYTHON_DOTENV_DISABLED="1", GOOGLE_API_KEY="offline",
                  GEMINI_MODEL="gemini-2.5-flash", ADZUNA_APP_ID="offline",
                  ADZUNA_APP_KEY="offline", LANGSMITH_TRACING="false",
                  LANGCHAIN_TRACING_V2="false")

import pytest


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    import socket
    original = socket.socket.connect

    def blocked(sock, address):
        # asyncio creates a loopback socket pair on Windows for Streamlit AppTest.
        if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
            return original(sock, address)
        raise AssertionError("Offline test attempted network access")
    monkeypatch.setattr("socket.socket.connect", blocked)

@pytest.fixture(autouse=True)
def usage_limits(monkeypatch):
    from agent import web_session

    for key in ("SCOUT_LIVE_ENABLED", "SCOUT_MAX_SESSION_RUNS", "SCOUT_MAX_DAILY_RUNS",
                "SCOUT_MAX_CONCURRENT", "SCOUT_ACCESS_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    usage = web_session.Usage()
    monkeypatch.setattr(web_session, "USAGE", usage)
    return usage
