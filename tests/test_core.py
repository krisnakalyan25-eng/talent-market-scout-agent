from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langgraph.types import Command
from agent import nodes, tools
from agent.analysis import analyze_compensation
from agent.graph import build_graph
from agent.schemas import HiringRequest, SearchPlan

PLAN = dict(primary_role="Analyst", location="London", country="gb",
            currency="GBP", title_variants=["Analyst"], target_count=100,
            results_per_page=50, max_days_old=30, assumptions=["UK market"])
JOB = dict(title="Analyst", location="London", salary_min=10, salary_max=30,
           salary_is_predicted=False, currency="GBP", salary_period="annual")


@pytest.mark.parametrize("flag", ["0", 0, False, "1", 1, True, None])
def test_flags(flag):
    result = analyze_compensation([dict(JOB, salary_is_predicted=flag)], "GBP")
    assert result["usable_observations"] == int(flag in ("0", 0, False))


def test_salary():
    rows = [dict(JOB, salary_min=i, salary_max=i+20) for i in (10, 20, 30)]
    rows += [dict(JOB, salary_period=p) for p in ("hourly", "monthly", None)]
    rows += [dict(JOB, currency="USD"), dict(JOB, salary_min=None),
             dict(JOB, salary_min=-1), dict(JOB, salary_min=100),
             dict(JOB, salary_min=float("nan")), {}]
    result = analyze_compensation(rows, "GBP")
    assert result["disclosed_count"] == 8
    assert result["disclosure_percentage"] == 66.67
    assert result["usable_observations"] == 5
    assert result["by_period"]["annual"]["median"] == 30
    assert result["by_period"]["annual"]["middle_50_band"] == [25, 35]
    assert result["by_period"]["hourly"]["p25"] is None
    assert sum(result["exclusions"].values()) == 7
    assert not analyze_compensation([], "GBP")["by_period"]


def test_records(monkeypatch):
    response = Mock(status_code=200, ok=True)
    response.json.return_value = {"results": [None, {}, dict(JOB, company=9, id=[])]}
    monkeypatch.setattr(tools, "request_with_retry", Mock(return_value=response))
    jobs = tools.fetch_jobs("Analyst", "London", "gb")["jobs"]
    assert len(jobs) == 1 and jobs[0]["company"] is None
    assert jobs[0]["salary_period"] == "annual"


@pytest.mark.parametrize("error", ["rate limit", "authentication"])
def test_partial(monkeypatch, error):
    titles = ["Analyst", "BI", "Finance"]
    calls = [dict(name="search_jobs", args={"role": t}) for t in titles]
    tool = Mock()
    tool.invoke.side_effect = [dict(success=True, jobs=[JOB]),
                               dict(success=False, error=error)]
    monkeypatch.setattr(nodes, "search_jobs", tool)
    state = nodes.execute_search_tools_node(dict(
        search_plan=dict(PLAN, title_variants=titles), tool_calls=calls))
    assert tool.invoke.call_count == 2
    assert state["raw_jobs"] == [JOB] and state["search_errors"]


def test_location(monkeypatch):
    classify = Mock(return_value={0: dict(relevance="uncertain", reason="Check city")})
    monkeypatch.setattr(nodes, "classify_relevance_batch", classify)
    jobs = [JOB, dict(JOB, location="London, Ontario")]
    result = nodes.filter_relevant_jobs_node(dict(search_plan=PLAN, unique_jobs=jobs,
                                                  raw_jobs=jobs, duplicate_count=0))
    assert classify.call_args.args[0] == jobs[1:]
    assert result["relevant_jobs"] == [JOB]


@pytest.mark.parametrize("mode", ["empty", "failed", "partial", "intake", "clarify"])
def test_graph(monkeypatch, mode):
    ask = HiringRequest(needs_clarification=True, questions=["Where?"])
    done = HiringRequest(needs_clarification=False, role="Analyst", location="London")
    intake = Mock()
    intake.invoke.side_effect = ([RuntimeError()] if mode == "intake" else
                                 [ask, RuntimeError()] if mode == "clarify" else
                                 [ask, ask, done])
    monkeypatch.setattr(nodes, "structured_llm", intake)
    planner = Mock()
    planner.invoke.return_value = SearchPlan(**PLAN)
    monkeypatch.setattr(nodes, "planning_llm", planner)
    selector = Mock()
    selector.invoke.return_value = SimpleNamespace(tool_calls=[
        dict(name="search_jobs", args={"role": "Analyst"}, id="a")])
    monkeypatch.setattr(nodes, "search_llm", selector)
    tool = Mock()
    failure = dict(success=False, error="rate limit")
    tool.invoke.return_value = failure if mode == "failed" else dict(
        success=True, jobs=[], total_available=0)
    if mode == "partial":
        tool.invoke.side_effect = [dict(success=True, jobs=[JOB], total_available=1), failure]
    monkeypatch.setattr(nodes, "search_jobs", tool)
    model = Mock()
    monkeypatch.setattr(nodes, "llm", model)
    model.with_structured_output.return_value.invoke.return_value = dict(
        title="Analyst", lead_skills=[], emphasis="scope")
    from agent import graph as graph_module
    visits = []

    def track(node):
        def run(state):
            visits.append(node.__name__)
            return node(state)
        return run

    stages = ["analyze_demand_node", "analyze_compensation_node",
              "analyze_skills_node", "generate_market_brief_node"]
    for name in stages:
        monkeypatch.setattr(graph_module, name, track(getattr(graph_module, name)))
    graph = build_graph()
    config = {"configurable": {"thread_id": mode}}
    result = graph.invoke({"user_request": "Analyst", "auto_approve": True}, config)
    for _ in range(2):
        if result.get("__interrupt__"):
            result = graph.invoke(Command(resume=["London"]), config)
    assert visits == ([] if mode in ("intake", "clarify") else
                      stages[:2] if mode == "failed" else stages)
    if mode in ("intake", "clarify"):
        assert result["status"] in ("intake_failed", "clarification_failed")
        tool.invoke.assert_not_called()
        return
    assert "UK market" in result["assumptions"]
    demand = result["demand_analysis"]
    if mode != "failed":
        brief = result["market_brief"]
        assert graph.get_state(config).values["market_brief"] == brief
        assert brief["run_notes"]["clarification_history"] == [
            {"questions": ["Where?"], "answers": ["London"]}] * 2
        assert model.with_structured_output.return_value.invoke.call_count == int(mode == "partial")
    if mode == "failed":
        assert "market_brief" not in result
        assert result["status"] == "collection_failed" and not demand["available"]
        assert tool.invoke.call_count == 1
    elif mode == "empty":
        assert result["broadening_attempts"] == 2
        assert demand["search_window_days"] == 90
        assert demand["total_relevant_postings"] == 0
    else:
        assert result["active_search_days"] == 30
        assert demand["search_window_days"] == 30
        assert result["compensation_analysis"]["usable_observations"] == 1
        assert result["search_errors"]

def test_reports(tmp_path):
    from agent.report import build_brief, write_brief, MarketBrief, SkillBatch
    from agent.analysis import analyze_demand

    jobs = [dict(JOB, description="SQL developer") for _ in range(11)]
    llm = Mock()
    extractor = llm.with_structured_output.return_value
    extractor.invoke.side_effect = [
        SkillBatch(postings=[dict(index=i, skills=["SQL", "sql", "Python"])
                             for i in range(10)]), RuntimeError()]
    state = dict(search_plan=PLAN, relevant_jobs=jobs, status="collection_completed_with_shortfall",
                 collection_stop_reason="Shortfall", demand_analysis=analyze_demand(jobs, 100, 30),
                 compensation_analysis=analyze_compensation(jobs, "GBP"))
    brief = build_brief(state, llm)
    assert extractor.invoke.call_count == 5
    assert brief.run_notes.skills_coverage["failed"] == 1
    assert brief.run_notes.synthesis.startswith("Deterministic fallback")
    assert brief.skills == {"sql": 10}
    assert brief.postings_analyzed_for_skills == 10
    write_brief(brief, tmp_path)
    assert MarketBrief.model_validate_json((tmp_path / "brief.json").read_bytes()) == brief
    assert "sql (10)" in (tmp_path / "brief.md").read_text(encoding="utf-8")
