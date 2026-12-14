from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langgraph.types import Command

from agent import nodes
from agent.graph import build_graph
from agent.report import MarketBrief, render_markdown
from agent.web_session import Session

REQUEST = dict(role="Analyst", location="London", needs_clarification=False)
PLAN = dict(primary_role="Analyst", title_variants=["Analyst"], location="London",
            country="gb", currency="GBP")
CONFIG = {"configurable": {"thread_id": "approval"}}


@pytest.fixture
def providers(monkeypatch):
    models = SimpleNamespace()
    for name in ("structured_llm", "planning_llm", "search_llm", "search_jobs",
                 "relevance_llm", "llm"):
        model = Mock()
        setattr(models, name, model)
        monkeypatch.setattr(nodes, name, model)
    models.structured_llm.invoke.return_value = REQUEST
    models.planning_llm.invoke.return_value = PLAN
    models.search_llm.invoke.return_value = SimpleNamespace(tool_calls=[
        dict(name="search_jobs", args={"role": "Analyst"})])
    models.search_jobs.invoke.return_value = dict(success=True, jobs=[], total_available=0)
    return models


def start(graph):
    return graph.invoke({"user_request": "Analyst in London"}, CONFIG)


def resume(graph, action="approve", **kwargs):
    return graph.invoke(Command(resume=dict(action=action, **kwargs)), CONFIG)


def test_original(providers):
    graph = build_graph()
    result = start(graph)
    assert result["__interrupt__"][0].value["type"] == "plan_approval"
    providers.search_llm.invoke.assert_not_called()
    providers.search_jobs.invoke.assert_not_called()
    result = resume(graph)
    assert result["approval_status"] == "approved"
    assert result["approved_plan"] == result["proposed_plan"]
    assert result["market_brief"]["run_notes"]["plan_edits"] == {}
    assert providers.planning_llm.invoke.call_count == 1


def test_rejected_edits(providers):
    graph = build_graph()
    start(graph)
    for edits in ({"location": "Paris"}, {"target_count": 0}, {"title_variants": [" "]}):
        result = resume(graph, "edit", edits=edits)
    assert result["status"] == "approval_failed"
    providers.search_llm.invoke.assert_not_called()
    providers.search_jobs.invoke.assert_not_called()


@pytest.mark.parametrize("field", ["currency", "country", "seniority", "work_mode", "primary_role"])
def test_protected_fields_and_cancel(providers, field):
    graph = build_graph()
    start(graph)
    retry = resume(graph, "edit", edits={field: "change"})
    assert retry["__interrupt__"][0].value["error"]
    assert resume(graph, "cancel")["approval_status"] == "cancelled"
    providers.search_jobs.invoke.assert_not_called()
    providers.search_llm.invoke.assert_not_called()


@pytest.mark.parametrize("days,windows", [(30, [30, 60, 90]), (75, [75, 90]), (90, [90])])
def test_edits_and_clarification(providers, days, windows):
    providers.structured_llm.invoke.side_effect = [
        dict(needs_clarification=True, questions=["Where?"]), {}, REQUEST]
    graph = build_graph()
    assert start(graph)["__interrupt__"][0].value["type"] == "clarification"
    pause = graph.invoke(Command(resume=["London"]), CONFIG)
    assert pause["__interrupt__"][0].value["type"] == "plan_approval"
    assert resume(graph, "edit", edits={"results_per_page": 51})["__interrupt__"]
    providers.search_jobs.invoke.assert_not_called()
    result = resume(graph, "edit", edits=dict(title_variants=["Analyst"], max_days_old=days,
                                               target_count=12, results_per_page=8))
    assert graph.get_state(CONFIG).values["approval_status"] == "edited"
    notes = result["market_brief"]["run_notes"]
    assert notes["approved_plan"]["results_per_page"] == 8
    assert notes["target"] == 12 and notes["proposed_plan"]["target_count"] == 100
    assert notes["clarification_history"][0]["answers"] == ["London"]
    assert "Retrying" in notes["llm_failures"][0]
    assert [c.args[0]["max_days_old"] for c in providers.search_jobs.invoke.call_args_list] == windows


def test_retry_all_stages(providers):
    providers.structured_llm.invoke.side_effect = [None, REQUEST]
    providers.planning_llm.invoke.side_effect = [dict(PLAN, country="zz"), PLAN]
    providers.search_llm.invoke.side_effect = [
        SimpleNamespace(tool_calls=[dict(name="search_jobs", args={"role": "Analyst", "page": 22})]),
        providers.search_llm.invoke.return_value]
    result = build_graph().invoke(dict(user_request="Analyst", auto_approve=True), CONFIG)
    assert result["approval_status"] == "auto_approved"
    assert len(result["market_brief"]["run_notes"]["llm_failures"]) == 3
    for model in [providers.structured_llm, providers.planning_llm, providers.search_llm]:
        assert model.invoke.call_count == 2
        assert "Correct" in model.invoke.call_args.args[0][0].content


@pytest.mark.parametrize("message,count", [("401 unauthorized", 1), ("429 rate limit", 1),
                                           ("parse error", 2)])
def test_exhaustion(providers, message, count):
    providers.structured_llm.invoke.side_effect = RuntimeError(message)
    result = start(build_graph())
    assert result["status"] == "intake_failed"
    assert providers.structured_llm.invoke.call_count == count
    assert message not in str(result)
    providers.search_jobs.invoke.assert_not_called()


def test_bad_tools_stop(providers):
    providers.search_llm.invoke.return_value = SimpleNamespace(tool_calls=[])
    graph = build_graph()
    start(graph)
    assert resume(graph)["status"] == "tool_selection_failed"
    assert providers.search_llm.invoke.call_count == 2
    providers.search_jobs.invoke.assert_not_called()


def test_partial_relevance(providers):
    duty = "Develop analytical insights from datasets"
    providers.relevance_llm.invoke.side_effect = [
        {"decisions": [dict(posting_index=0, relevance="relevant", primary_duty=duty,
                            reason="Core duty"), dict(posting_index=1, relevance="bogus")]},
        {"decisions": [dict(posting_index=2, relevance="irrelevant", reason="Unrelated")]}]
    errors = []
    result = nodes.classify_relevance_batch([dict(description=duty, location="London")]*2,
                                             PLAN, errors)
    assert len(errors) == 2 and result[0]["relevance"] == "relevant"
    assert result[1]["relevance"] == "uncertain"


@pytest.mark.parametrize("sample", ["clear_request", "ambiguous_request"])
def test_legacy_report(sample):
    folder = Path("samples") / sample
    brief = MarketBrief.model_validate_json((folder / "brief.json").read_bytes())
    assert brief.run_notes.approved_plan is None
    assert render_markdown(brief) == (folder / "brief.md").read_text(encoding="utf8")


def test_session(providers, monkeypatch):
    a, b = Session(), Session()
    with monkeypatch.context() as disabled:
        disabled.setenv("SCOUT_LIVE_ENABLED", "false")
        assert not a.enqueue("Analyst", 0)
    for session in (a, b):
        assert session.enqueue("Analyst", 0)
        assert not session.enqueue("Analyst", 0)
        session.execute(build_graph)
        session.execute(build_graph)
        assert session.pending["type"] == "plan_approval"
    assert a.graph is not b.graph and a.thread_id != b.thread_id
    assert a.enqueue({"action": "cancel"}, a.revision)
    a.execute(build_graph)
    assert a.status == "cancelled" and b.status == "waiting"
    assert b.enqueue({"action": "approve"}, b.revision)
    b.execute(build_graph)
    assert b.result and not a.result
    assert providers.structured_llm.invoke.call_count == 2
    a.reset()
    assert a.runs == 1 and not a.enqueue("replay", 0)


def test_provider_batch_and_synthesis_auth(providers):
    from agent.schemas import JobRelevanceBatch
    from agent.report import synthesize

    providers.relevance_llm.invoke.side_effect = [
        JobRelevanceBatch.model_validate({"decisions": [
            dict(posting_index=0, relevance="irrelevant", reason="Different role"),
            dict(posting_index=1, relevance="invalid", reason="Unknown")]}),
        RuntimeError("429 rate limit")]
    errors = []
    rows = nodes.classify_relevance_batch([{}, {}], PLAN, errors)
    assert rows[0]["relevance"] == "irrelevant" and rows[1]["relevance"] == "uncertain"
    assert len(errors) == 2
    model = providers.llm.with_structured_output.return_value
    model.invoke.side_effect = PermissionError("403")
    _, mode = synthesize(providers.llm, ["Analyst"], {}, None, 1, errors)
    assert model.invoke.call_count == 1 and mode.startswith("Deterministic fallback")


def test_cli_auto_approve(monkeypatch, tmp_path, providers):
    import main
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["main.py", "--auto-approve", "--request", "Analyst"])
    main.main()
    report = next(tmp_path.glob("reports/*/brief.json"))
    assert MarketBrief.model_validate_json(report.read_bytes()).run_notes.approval_status == "auto_approved"


def test_web_session_limits_and_private_error():
    flow = Session()
    for i in range(2):
        assert flow.enqueue("Analyst", flow.revision)
        flow.execute(Mock(side_effect=RuntimeError("private payload")))
        assert flow.status == "failed" and "private payload" not in flow.error
        flow.reset()
    assert not flow.enqueue("Analyst", flow.revision)
