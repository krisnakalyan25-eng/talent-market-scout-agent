"""Offline checks for the model failure boundary and browser error handling."""
from types import SimpleNamespace

import pytest
from google.genai.errors import ClientError, ServerError
from langchain_google_genai.chat_models import GoogleInvalidRequestError

from agent.recovery import recover
from test_app import button, open_page
from test_workflow import providers


def entries(caplog):
    return [r for r in caplog.records if r.name == "agent.recovery"]


def test_cloud_intake_failure_logged_only_on_server(providers, caplog):
    message = "Authorization: Bearer private-token https://example.invalid/?key=private-key"
    error = ServerError(503, {"error": {"status": "UNAVAILABLE", "message": message}})
    providers.structured_llm.invoke.side_effect = error
    page = open_page()
    page.text_area[0].input("Private hiring request").run()
    button(page, "Analyze Talent Market")
    assert [e.value for e in page.error] == [
        "The model could not read the request. Check model access."]
    providers.search_jobs.invoke.assert_not_called()
    records = entries(caplog)
    assert len(records) == 2
    for number, record in enumerate(records, start=1):
        assert not record.exc_info
        assert record.getMessage() == (
            "model_failure operation=intake exception=ServerError http_status=503 "
            f"provider_status=UNAVAILABLE reason=unknown attempt={number} retry={number == 1}")
    for value in ("Authorization", "private-token", "example.invalid", "private-key",
                  "Private hiring request"):
        assert value not in caplog.text


def test_wrapped_google_error_allows_only_known_reason(providers, caplog):
    cause = ClientError(400, {"error": {
        "status": "INVALID_ARGUMENT", "message": "hidden-message",
        "details": [{"reason": "API_KEY_INVALID", "metadata": {"key": "hidden-key"}}]}})
    error = GoogleInvalidRequestError("hidden-model-name")
    error.__cause__ = cause
    providers.structured_llm.invoke.side_effect = error
    from agent.nodes import intake_node

    assert intake_node({"user_request": "Analyst"})["status"] == "intake_failed"
    assert len(entries(caplog)) == 1
    assert "exception=GoogleInvalidRequestError http_status=400" in caplog.text
    assert "provider_status=INVALID_ARGUMENT reason=API_KEY_INVALID attempt=1 retry=False" in caplog.text
    assert "hidden-" not in caplog.text


@pytest.mark.parametrize("code", [403, 429])
def test_response_status_and_untrusted_fields(code, caplog):
    error = RuntimeError("hidden-message")
    error.response = SimpleNamespace(status_code=code, headers={"Authorization": "hidden-token"})
    error.status = "HIDDEN_STATUS"
    error.details = {"details": [{"reason": "HIDDEN_REASON"}]}
    error.code = code

    def fail(prompt):
        raise error

    assert recover("hidden-operation", [], fail, [], "hidden-feedback") is None
    assert len(entries(caplog)) == 1
    assert f"http_status={code} provider_status=unknown reason=unknown" in caplog.text
    assert "hidden" not in caplog.text.lower()


def test_invalid_hiring_response_has_no_provider_status(providers, caplog):
    from agent.nodes import intake_node

    providers.structured_llm.invoke.side_effect = [
        {"needs_clarification": "hidden-invalid-value"},
        {"role": "Analyst", "location": "London", "needs_clarification": False}]
    assert intake_node({"user_request": "Analyst"})["status"] == "intake_completed"
    assert len(entries(caplog)) == 1
    assert "exception=ValidationError http_status=unknown provider_status=unknown" in caplog.text
    assert "hidden-invalid-value" not in caplog.text
