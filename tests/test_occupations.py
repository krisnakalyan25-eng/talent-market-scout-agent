"""Synthetic offline fixtures. No live descriptions are reproduced."""
from unittest.mock import Mock

import pytest

from agent import nodes, tools
from agent.analysis import clear_location_match
from agent.schemas import JobRelevanceBatch

PLAN = dict(primary_role="Software Engineer", location="Austin, Texas, United States",
            title_variants=["Software Engineer", "Software Developer", "SWE"], target_count=100)
CITY = "Austin, Travis County"
AREA = ["US", "Texas", "Travis County", "Austin"]
DUTY = "Design and build cloud-based services for customers."


def run(monkeypatch, jobs, decisions=(), cache=None, **constraints):
    model = Mock()
    model.invoke.return_value = JobRelevanceBatch(decisions=[
        dict(posting_index=i, relevance=label, primary_duty=quote, reason="Synthetic fixture")
        for i, (label, quote) in enumerate(decisions)])
    monkeypatch.setattr(nodes, "relevance_llm", model)
    result = nodes.filter_relevant_jobs_node(dict(
        search_plan=dict(PLAN, **constraints), raw_jobs=jobs, unique_jobs=jobs,
        duplicate_count=0, relevance_cache=cache or {}))
    assert not result["relevance_errors"]
    assert model.invoke.call_count == int(bool(decisions))
    return result


@pytest.mark.parametrize("title,location", [
    ("Confluent - Staff Software Engineer - Infrastructure", CITY),
    ("Software Engineer", CITY), ("Senior Software Engineer", "Austin, Texas"),
    ("Software Development Engineer", "Austin"), ("Staff Software Engineer", "Austin, TX"),
    ("Backend Software Engineer", CITY), ("Software Developer", PLAN["location"]),
    ("Senior Data Analyst", "Bengaluru, Karnataka")])
def test_clear_with_truncated_description(monkeypatch, title, location):
    job = dict(title=title, location=location, description="Join us...")
    extra = dict(primary_role="Data Analyst", location="Bangalore, India") if "Analyst" in title else {}
    assert run(monkeypatch, [job], **extra)["relevant_jobs"] == [job]


@pytest.mark.parametrize("location,area", [
    ("Dallas, Texas", []), ("Austin, Minnesota", []), ("Austin, Canada", AREA),
    ("Pflugerville, Travis County", AREA), (CITY, AREA[:-1] + ["Dallas"]),
    (CITY, ["US", "Minnesota", "Austin"]), (CITY, ["Canada", "Texas", "Austin"])])
def test_conflict_cannot_be_overridden(monkeypatch, location, area):
    job = dict(title="Software Engineer", location=location, location_area=area, description=DUTY)
    result = run(monkeypatch, [job], [("relevant", DUTY)])
    assert result["uncertain_jobs"] == [job]


@pytest.mark.parametrize("title", ["Software Engineering Manager", "Data Engineer",
                                   "Sales Engineer", "Software Engineering Recruiter"])
def test_wrong_occupation(monkeypatch, title):
    job = dict(title=title, location=CITY, description="Work with software engineering teams")
    assert run(monkeypatch, [job])["rejected_jobs"] == [job]


@pytest.mark.parametrize("constraint", [{"seniority": "Junior"}, {"work_mode": "Remote"}])
def test_constraints_require_review(monkeypatch, constraint):
    job = dict(title="Senior Software Engineer", location=CITY)
    assert run(monkeypatch, [job], [("uncertain", None)], **constraint)["uncertain_count"] == 1


def test_adjacent_evidence_and_cache(monkeypatch):
    jobs = [dict(title="Platform Specialist", location=CITY, description=DUTY, id=i)
            for i in range(3)]
    jobs[2]["description"] = ""
    result = run(monkeypatch, jobs, [
        ("relevant", "Design and build cloud based services"),
        ("relevant", "Develop and test payment systems"), ("uncertain", None)])
    assert result["relevant_jobs"] == jobs[:1]
    assert result["uncertain_jobs"] == jobs[1:]
    assert len(result["relevance_cache"]) == 2
    expanded = [jobs[0], dict(title="Software Engineer", location=CITY)]
    second = run(monkeypatch, expanded, cache=result["relevance_cache"])
    assert second["relevance_cache_hits"] == 1 and second["relevant_count"] == 2


def test_normalized_area_and_pay(monkeypatch):
    response = Mock(status_code=200, ok=True)
    area = ["US", "Washington", "King County", "Seattle"]
    response.json.return_value = {"results": [dict(title="Software Engineer",
        location=dict(display_name="Seattle, King County", area=area),
        salary_min=31, salary_max=44, salary_is_predicted="0")]}
    monkeypatch.setattr(tools, "request_with_retry", Mock(return_value=response))
    job = tools.fetch_jobs("Software Engineer", "Seattle", "us")["jobs"][0]
    assert job["location_area"] == area
    assert clear_location_match("Seattle, Washington, United States", job["location"], area)
    assert (job["salary_min"], job["salary_max"], job["salary_is_predicted"],
            job["salary_period"]) == (31, 44, "0", None)

def test_missing_field_is_local_to_one_decision(monkeypatch):
    jobs = [dict(title="Platform Specialist", location=CITY, description=DUTY)] * 2
    model = Mock()
    model.invoke.return_value = JobRelevanceBatch.model_validate({"decisions": [
        dict(posting_index=0, relevance="relevant", reason="No quote"),
        dict(posting_index=1, relevance="relevant", reason="Core duty", primary_duty=DUTY)]})
    monkeypatch.setattr(nodes, "relevance_llm", model)
    decisions = nodes.classify_relevance_batch(jobs, PLAN)
    assert decisions[0]["relevance"] == "uncertain"
    assert decisions[1]["relevance"] == "relevant"
