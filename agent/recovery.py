"""One application retry per operation, with safe diagnostics."""
import logging
import re
from collections import Counter

from langchain_core.messages import SystemMessage
from pydantic import ValidationError


logger = logging.getLogger(__name__)

# Only report known metadata. SDK exception messages and response bodies can
# contain request data, credentials and user input.
_OPERATIONS = {"intake", "clarification", "Planning", "Tool selection", "Relevance", "Synthesis"}
_PROVIDER_STATUSES = {
    "INVALID_ARGUMENT", "FAILED_PRECONDITION", "UNAUTHENTICATED", "PERMISSION_DENIED",
    "NOT_FOUND", "RESOURCE_EXHAUSTED", "INTERNAL", "UNAVAILABLE", "DEADLINE_EXCEEDED",
    "CANCELLED", "ABORTED", "OUT_OF_RANGE", "UNIMPLEMENTED", "DATA_LOSS", "UNKNOWN",
}
_KEY_REASONS = {
    "API_KEY_INVALID", "API_KEY_EXPIRED", "API_KEY_SERVICE_BLOCKED",
    "API_KEY_IP_ADDRESS_BLOCKED", "API_KEY_HTTP_REFERRER_BLOCKED",
    "SERVICE_DISABLED", "BILLING_DISABLED",
}


def _log_failure(label, exc, attempt, retry):
    operation = label if label in _OPERATIONS else "other"
    if re.fullmatch(r"Skills batch [0-9]{1,3}", label):
        operation = "skills"
    status = category = reason = None
    current = exc
    # LangChain can wrap a Google SDK exception with the HTTP metadata on its cause.
    for _ in range(4):
        if current is None:
            break
        for source, field in ((current, "code"), (current, "status_code"),
                              (getattr(current, "response", None), "status_code")):
            value = getattr(source, field, None)
            if status is None and isinstance(value, int) and 400 <= value <= 599:
                status = int(value)
        value = getattr(current, "status", None)
        if isinstance(value, str) and value in _PROVIDER_STATUSES:
            category = value
        details = getattr(current, "details", None)
        if isinstance(details, dict):
            error = details.get("error", details)
            items = error.get("details") if isinstance(error, dict) else None
            if isinstance(items, list):
                for item in items:
                    value = item.get("reason") if isinstance(item, dict) else None
                    if isinstance(value, str) and value in _KEY_REASONS:
                        reason = value
        current = current.__cause__ or current.__context__
    logger.warning(
        "model_failure operation=%s exception=%s http_status=%s provider_status=%s "
        "reason=%s attempt=%d retry=%s",
        operation, type(exc).__name__, status or "unknown", category or "unknown",
        reason or "unknown", attempt, retry,
    )


def terminal_error(exc):
    for _ in range(4):
        if exc is None:
            break
        text = f"{type(exc).__name__} {exc} {getattr(exc, 'status_code', '')} {getattr(exc, 'code', '')}".lower()
        if any(token in text for token in (
            "401", "403", "429", "authentication", "permission", "unauthorized",
            "forbidden", "api key", "api_key", "rate limit", "ratelimit",
            "resource_exhausted", "resourceexhausted", "quota", "too many requests"
        )):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def recover(label, messages, operation, errors, feedback):
    for attempt in (1, 2):
        try:
            result = operation(messages)
            if result is None:
                raise ValueError("Empty output")
            return result
        except Exception as exc:
            stop = terminal_error(exc) and not isinstance(exc, ValidationError)
            reason = "provider access or quota" if stop else type(exc).__name__
            retry = not stop and attempt == 1
            _log_failure(label, exc, attempt, retry)
            errors.append(f"{label} attempt {attempt} failed ({reason})." +
                          (" Retrying once." if retry else ""))
            if not retry:
                return None
            # Gemini accepts one system instruction. Keep the original payload intact.
            instruction = "Correct the previous response. " + feedback
            if messages and isinstance(messages[0], SystemMessage):
                instruction += "\n" + messages[0].content
                messages = messages[1:]
            messages = [SystemMessage(content=instruction), *messages]


def valid_batch_rows(rows, schema):
    """Keep parsed siblings if one row fails provider-side Pydantic decoding."""
    if not isinstance(rows, list):
        raise ValueError("Expected a batch list")
    valid = []
    for row in rows:
        try:
            valid.append(schema.model_validate(row, strict=True))
        except ValidationError:
            # The index-set check in indexed_rows detects the missing row.
            continue
    return valid


def indexed_rows(label, messages, invoke, schema, field, index, expected, errors):
    """Retain unambiguous rows even if a second response is incomplete."""
    saved = {}
    expected = set(expected)

    def collect(prompt):
        raw = invoke(prompt)
        rows = raw.get(field) if isinstance(raw, dict) else getattr(raw, field, None)
        valid = valid_batch_rows(rows, schema)
        counts = Counter(getattr(row, index) for row in valid)
        for row in valid:
            key = getattr(row, index)
            if key in expected and counts[key] == 1:
                saved.setdefault(key, row)
        if len(rows) != len(expected) or len(valid) != len(rows) or set(counts) != expected:
            raise ValueError("Missing, duplicate or unexpected index")
        return saved

    recover(label, messages, collect, errors,
            "Return every original index exactly once with all required fields and valid labels.")
    return saved
