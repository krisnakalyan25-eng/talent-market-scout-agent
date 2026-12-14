import json
import threading
from unittest.mock import Mock

import pytest
from langgraph.types import Send

from agent import graph, nodes
from agent.report import SkillBatch, extract_batch
from test_workflow import providers, CONFIG


@pytest.mark.parametrize("size", [0, 1, 27, 206])
def test_send_merge_once(providers, monkeypatch, size):
    jobs = [dict(title="Analyst", location="London", id=i, description="Senior Software Engineer AWS Amazon Web Services SQL")
            for i in range(size)]
    if size > 20:
        jobs[4]["description"] = None
    provider = providers.search_jobs
    provider.invoke.return_value = dict(success=True, jobs=jobs, total_available=0)
    assert graph.dispatch_skills({"collection_completed": True, "relevant_jobs": []}) == "analyze_skills"
    if size:
        assert all(isinstance(x, Send) for x in graph.dispatch_skills(
            {"collection_completed": True, "relevant_jobs": jobs}))
    lock = threading.Lock()
    release = threading.Event()
    both_started = threading.Barrier(2, timeout=15)
    finished = []
    active = peak = 0

    def generate(schema):
        def process(messages):
            nonlocal active, peak
            if schema is not SkillBatch:
                return dict(title="Analyst", lead_skills=["aws", "sql"], emphasis="skills")
            batch = json.loads(messages[-1].content)
            first = batch[0][0]
            with lock:
                active += 1
                peak = max(peak, active)
            try:
                if size > 20 and first in (0, 11):
                    # Either worker may start first. Coordinate completion only.
                    both_started.wait()
                    if first == 0:
                        assert release.wait(15)
                if first == 21:
                    raise RuntimeError("401 authentication failed")
                return {"postings": [dict(index=i, skills=["AWS", "amazon web services",
                                                           "Senior Software Engineer", "SQL", "sql", "fabricated"]) for i, _ in batch]}
            finally:
                with lock:
                    finished.append(first)
                    active -= 1
                if first == 11:
                    release.set()
        return Mock(invoke=process)

    providers.llm.with_structured_output.side_effect = generate
    merge = graph.analyze_skills_node
    calls = []

    def counted(state):
        calls.append(True)
        return merge(state)

    monkeypatch.setattr(graph, "analyze_skills_node", counted)
    result = graph.build_graph().invoke(dict(user_request="Analyst", auto_approve=True), CONFIG)
    assert calls == [True] and result["market_brief"]
    assert peak <= 2
    skills = result["skills_analysis"]
    assert skills["analyzed_indices"] == sorted(skills["analyzed_indices"])
    assert skills["with_skills"] == skills["analyzed"]
    assert skills["skill_coverage_pct"] == skills["coverage_pct"]
    if size == 0:
        assert finished == [] and not skills["counts"]
    elif size == 1:
        assert finished == [0] and skills["counts"] == {"aws": 1, "sql": 1}
    else:
        assert peak == 2 and finished.index(11) < finished.index(0)
        assert finished.count(21) == 1
        assert skills["missing"] == 1
        assert skills["failed_indices"] == list(range(21, min(31, size)))
        count = size - 1 - skills["failed"]
        assert skills["counts"] == {"aws": count, "sql": count}
        assert result["market_brief"]["run_notes"]["llm_failures"]


def test_partial_worker(providers):
    model = providers.llm.with_structured_output.return_value
    model.invoke.side_effect = [
        SkillBatch.model_validate({"postings": [{"index": 7, "skills": ["SQL"]}, {"index": 8, "skills": None}]}),
        {"postings": [{"index": 8, "skills": ["JS"]}]}]
    result = extract_batch(dict(rows=[(7, "SQL"), (8, "JS")], batch_id=2), providers.llm)
    assert result["mentions"] == {7: ["sql"], 8: ["javascript"]}
    assert not result["failed"] and model.invoke.call_count == 2
