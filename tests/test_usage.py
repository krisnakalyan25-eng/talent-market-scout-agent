from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event

import pytest

from agent import web_session as web
from agent.graph import build_graph
from test_workflow import providers


def test_two_concurrent_slots_and_release(usage_limits):
    entered = Barrier(3, timeout=15)
    release = Event()

    def hold():
        entered.wait()
        assert release.wait(15)
        raise RuntimeError("private provider message")

    sessions = [web.Session() for _ in range(3)]
    for session in sessions:
        assert session.enqueue("Analyst", 0)
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(session.execute, hold) for session in sessions[:2]]
        try:
            entered.wait()
            assert usage_limits.active == 2
            assert web.Session().blocked() == web.LIMIT_MESSAGE
            # A third request queued before either run started must still be denied.
            sessions[2].execute(lambda: pytest.fail("exceeded concurrent limit"))
            assert sessions[2].status == "idle" and sessions[2].runs == 0
            assert usage_limits.starts == 2
        finally:
            release.set()
        for future in futures:
            future.result()
    assert usage_limits.active == 0 and not sessions[2].blocked()
    assert all("private" not in s.error for s in sessions)


def test_atomic_daily_ceiling_and_utc_reset(usage_limits, monkeypatch):
    sessions = [web.Session() for _ in range(20)]
    for session in sessions:
        assert session.enqueue("Software Engineer", 0)

    def fail():
        raise RuntimeError("failed start")

    # Queue before the day fills, then contend for the last slot.
    for session in sessions[:9]:
        session.execute(fail)
    gate = Barrier(11, timeout=15)

    def race(session):
        gate.wait()
        session.execute(fail)

    with ThreadPoolExecutor(max_workers=11) as pool:
        list(pool.map(race, sessions[9:]))
    assert sum(s.runs for s in sessions) == usage_limits.starts == 10
    assert usage_limits.active == 0
    fresh = web.Session()
    assert not fresh.enqueue("Analyst", 0)
    tomorrow = usage_limits.day + timedelta(days=1)
    monkeypatch.setattr(web, "utc_day", lambda: tomorrow)
    assert fresh.enqueue("Analyst", 0)
    fresh.execute(fail)
    assert usage_limits.starts == 1


def test_same_session_duplicate_race(providers, usage_limits):
    flow = web.Session()
    with ThreadPoolExecutor(max_workers=8) as pool:
        accepted = list(pool.map(lambda _: flow.enqueue("Analyst", 0), range(8)))
        list(pool.map(lambda _: flow.execute(build_graph), range(8)))
    assert sum(accepted) == usage_limits.starts == 1
    assert flow.status == "waiting" and not flow.busy
    assert providers.structured_llm.invoke.call_count == 1
    assert usage_limits.active == 0


def test_resume_rechecks_capacity_without_losing_pause(providers, usage_limits, monkeypatch):
    flow = web.Session()
    assert flow.enqueue("Analyst", 0)
    flow.execute(build_graph)
    saved = flow.pending
    assert flow.enqueue({"action": "approve"}, flow.revision)
    monkeypatch.setenv("SCOUT_MAX_CONCURRENT", "0")
    flow.execute(build_graph)
    assert flow.pending == saved and flow.status == "waiting"
    assert not flow.enqueue({"action": "approve"}, flow.revision)
    assert flow.enqueue({"action": "cancel"}, flow.revision)
    flow.execute(build_graph)
    assert flow.status == "cancelled" and usage_limits.starts == 1
    providers.search_jobs.invoke.assert_not_called()


@pytest.mark.parametrize("field", ["ADZUNA_APP_ID", "ADZUNA_APP_KEY", "GOOGLE_API_KEY", "GEMINI_MODEL"])
def test_missing_credential_blocks_execution(monkeypatch, field, usage_limits):
    flow = web.Session()
    assert flow.enqueue("Analyst", 0)
    monkeypatch.delenv(field)
    flow.execute(lambda: pytest.fail("Missing credential"))
    assert flow.blocked() == web.UNAVAILABLE and usage_limits.starts == 0


@pytest.mark.parametrize("value", ["", "  ", "12345", "!!!", "a"*1201, None])
def test_invalid_drafts(value):
    assert not web.Session().enqueue(value, 0)


def test_configurable_caps(monkeypatch):
    monkeypatch.setenv("SCOUT_MAX_SESSION_RUNS", "1")
    assert web.Session(runs=1).blocked() == web.LIMIT_MESSAGE
    monkeypatch.setenv("SCOUT_MAX_SESSION_RUNS", "99")
    assert web.Session(runs=2).blocked() == web.LIMIT_MESSAGE
    monkeypatch.setenv("SCOUT_MAX_DAILY_RUNS", "invalid")
    assert web.Session().blocked() == web.LIMIT_MESSAGE
