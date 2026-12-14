import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import TABS, stage_labels
from test_workflow import providers

from agent.web_session import LIMIT_MESSAGE, UNAVAILABLE


def open_page():
    page = AppTest.from_file("../app.py", default_timeout=40).run()
    assert not page.exception and not page.error
    return page


def button(page, label):
    return next(b for b in page.button if b.label == label).click().run()


def test_public_without_credentials(monkeypatch, providers):
    for name in ("GOOGLE_API_KEY", "GEMINI_MODEL", "ADZUNA_APP_ID",
                 "ADZUNA_APP_KEY", "SCOUT_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    page = open_page()
    assert not page.metric and not page.tabs and not page.get("download_button")
    assert page.text_area[0].label == "Hiring request"
    assert next(b for b in page.button if b.label == "Analyze Talent Market").disabled
    assert not page.text_input
    assert any(item.value == UNAVAILABLE for item in page.info)
    button(page, "Data Analyst in Bangalore")
    assert page.text_area[0].value == "I want to hire a Data Analyst in Bangalore."
    assert next(b for b in page.button if b.label == "Analyze Talent Market").disabled
    button(page, "Engineer in Texas")
    assert page.text_area[0].value == "I want to hire an Engineer in Texas."
    button(page, "Explore Sample Reports")
    for index, (folder, values) in enumerate([
            ("clear_request", ["69", "58", "11.59%", "Competitive"]),
            ("ambiguous_request", ["72", "48", "54.17%", "Competitive"])]):
        page.selectbox[0].select_index(index).run()
        assert not page.exception and not page.error
        assert [m.value for m in page.metric] == values
        assert [tab.label for tab in page.tabs] == list(TABS)
        assert [b.label for b in page.get("download_button")] == ["Download JSON", "Download Markdown"]
        charts = page.get("vega_lite_chart")
        assert len(charts) == 3
        specs = [json.loads(chart.proto.spec)["encoding"] for chart in charts]
        assert specs[0]["y"]["field"] == specs[2]["y"]["field"] == "category"
        assert specs[1]["x"]["sort"] == ["≤ 7d", "≤ 30d", "≤ 60d", "≤ 90d"]
        source = json.loads((Path("samples") / folder / "brief.json").read_text(encoding="utf8"))
        assert specs[0]["y"]["sort"][0] == source["demand"]["top_employers"][0]["name"]
        assert specs[2]["y"]["sort"] == list(source["skills"])[:10]
        assert any("unavailable" in item.value.lower() for item in page.info)
    button(page, "Start New Analysis")
    assert not page.error and not page.exception and not page.tabs and page.text_area[0].value == ""
    for label in ("How It Works", "About and Methodology", "New Analysis"):
        button(page, label)
        assert not page.exception and not page.error
    providers.structured_llm.invoke.assert_not_called()
    providers.search_jobs.invoke.assert_not_called()


def test_browser_pause_reruns_and_downloads(providers, usage_limits):
    providers.structured_llm.invoke.side_effect = [
        dict(needs_clarification=True, questions=["Which city?"]),
        dict(role="Analyst", location="London", needs_clarification=False)]
    page = open_page()
    assert not page.text_input and not any("Unlock" in b.label for b in page.button)
    assert next(b for b in page.button if b.label == "Analyze Talent Market").disabled
    page.text_area[0].input("   ").run()
    assert next(b for b in page.button if b.label == "Analyze Talent Market").disabled
    providers.structured_llm.invoke.assert_not_called()
    page.text_area[0].input("Analyst").run()
    assert not next(b for b in page.button if b.label == "Analyze Talent Market").disabled
    button(page, "Analyze Talent Market")
    thread = page.session_state.workflow.thread_id
    page.run()
    assert providers.structured_llm.invoke.call_count == 1
    assert page.session_state.stage == 1 and page.session_state.asked
    assert [x.value for x in page.text] == ["Analyst", "Which city?"]
    page.text_input[0].input("London").run()
    button(page, "Sample Reports")
    button(page, "Resume Analysis")
    assert page.text_input[0].value == "London"
    button(page, "Continue")
    page.run()
    assert page.session_state.workflow.pending["type"] == "plan_approval"
    assert page.session_state.stage == 2
    assert providers.planning_llm.invoke.call_count == 1
    providers.search_jobs.invoke.assert_not_called()
    page.number_input[0].set_value(90)
    button(page, "Approve and Analyze")
    page.run()
    assert page.session_state.workflow.thread_id == thread
    assert not page.exception and not page.error and len(page.get("download_button")) == 2
    assert page.session_state.stage == 4
    assert not page.get("vega_lite_chart")
    assert any("No relevant postings" in x.value for x in page.info)
    assert usage_limits.starts == 1 and usage_limits.active == 0
    assert providers.search_jobs.invoke.call_count == 1
    assert providers.search_jobs.invoke.call_args.args[0]["max_days_old"] == 90
    button(page, "Start New Analysis")
    assert page.session_state.workflow.runs == 1 and not page.session_state.workflow.result


@pytest.mark.parametrize("clarification", [True, False])
def test_cancel_at_pause(monkeypatch, providers, clarification):
    if clarification:
        providers.structured_llm.invoke.return_value = dict(needs_clarification=True, questions=["Role?"])
    page = open_page()
    button(page, "Engineer in Texas")
    button(page, "Analyze Talent Market")
    if not clarification:
        page.text_area[0].input("A\nB\nC\nD\nE\nF")
        button(page, "Approve and Analyze")
        assert page.warning and page.session_state.stage == 2
        assert not page.session_state.asked
    button(page, "Cancel")
    assert page.session_state.workflow.status == "cancelled"
    providers.search_llm.invoke.assert_not_called()
    providers.search_jobs.invoke.assert_not_called()


def test_workflow_labels():
    assert stage_labels(2, False, "waiting") == ["Complete", "Skipped", "Current", "Pending", "Pending"]
    assert stage_labels(3, True, "running") == ["Complete"]*3 + ["Current", "Pending"]
    assert stage_labels(2, True, "cancelled")[2:] == ["Cancelled", "Pending", "Pending"]
    assert stage_labels(4, True, "done") == ["Complete"]*5

def test_compensation_periods_and_single_observation():
    page = AppTest.from_string("""
from agent.analysis import analyze_compensation
from dashboard import compensation_panel
jobs = [dict(salary_min=x, salary_max=x+20, currency="USD",
             salary_period=period, salary_is_predicted=False)
        for x, period in [(20, "hourly"), (40, "hourly"), (5000, "monthly")]]
compensation_panel(analyze_compensation(jobs, "USD"))
""", default_timeout=40).run()
    assert not page.exception
    assert [m.value for m in page.metric] == [
        "USD 40.00", "USD 35.00 – 45.00", "USD 5,010.00", "Unavailable"]


def test_fresh_browser_cannot_bypass_daily_limit(providers, monkeypatch):
    monkeypatch.setenv("SCOUT_MAX_DAILY_RUNS", "1")
    first = open_page()
    button(first, "Engineer in Texas")
    button(first, "Analyze Talent Market")
    assert first.session_state.workflow.pending["type"] == "plan_approval"
    other = open_page()
    button(other, "Data Analyst in Bangalore")
    assert any(i.value == LIMIT_MESSAGE for i in other.info)
    assert next(b for b in other.button if b.label == "Analyze Talent Market").disabled
    assert other.session_state.workflow.runs == 0
    assert providers.structured_llm.invoke.call_count == 1
    button(other, "Explore Sample Reports")
    assert len(other.get("download_button")) == 2
    button(first, "Approve and Analyze")
    assert first.session_state.workflow.result
    assert providers.structured_llm.invoke.call_count == 1


def test_operator_disabled(monkeypatch, providers):
    monkeypatch.setenv("SCOUT_LIVE_ENABLED", "false")
    page = open_page()
    button(page, "Engineer in Texas")
    assert any(i.value == UNAVAILABLE for i in page.info)
    assert next(b for b in page.button if b.label == "Analyze Talent Market").disabled
    button(page, "Explore Sample Reports")
    assert len(page.metric) == 4
    providers.structured_llm.invoke.assert_not_called()
