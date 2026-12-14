"""One application retry per operation, with safe diagnostics."""
from collections import Counter

from langchain_core.messages import SystemMessage
from pydantic import ValidationError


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
