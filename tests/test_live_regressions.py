from unittest.mock import Mock

import pytest

from agent import nodes
from agent.analysis import clear_location_match
from agent.report import confidence
from agent.schemas import JobRelevanceBatch


@pytest.mark.parametrize("request_city,actual,expected", [
    ("Bangalore, India", "Bangalore, Karnataka", True),
    ("  BENGALURU , India ", " Bangalore , Karnataka, INDIA ", True),
    ("Bangalore", "Bengaluru", True),
    ("Austin, Texas", "Austin, Texas, United   States", True),
    ("Austin, TX", "Austin, Texas, USA", True),
    ("Austin, Texas", "Dallas, Texas", False),
    ("Austin, Texas", "Austin, Minnesota", False),
    ("Bangalore, India", "Mysore, Karnataka, India", False),
    ("Bangalore", "Bangalore Rural, Karnataka", False),
    ("Bangalore, India", None, False),
    ("London", "London, Ontario", False),
])
def test_location(request_city, actual, expected):
    assert clear_location_match(request_city, actual) is expected


@pytest.mark.parametrize("constraints", [{}, {"seniority": "Senior"}, {"work_mode": "Remote"}])
def test_responsibilities(monkeypatch, constraints):
    plan = dict(primary_role="Data Analyst", location="Bangalore, India",
                title_variants=["Data Analyst", "Business Analyst", "BI Developer"],
                target_count=100, **constraints)
    duty = "Analyze sales trends and explain findings to decision makers"
    jobs = [dict(title=title, description=text, location="Bengaluru, Karnataka")
            for title, text in [
                ("Consultant - Environmental", "Inspect sites and use SQL for reporting"),
                ("Business Analyst", duty),
                ("BI Developer", "SQL and reporting"),
                ("Data Analyst Trainer", "Teach courses on data analysis"),
                ("Data Analyst", duty)]]
    model = Mock()
    labels = ["irrelevant", "relevant", "relevant", "irrelevant", "uncertain"]
    quotes = [None, duty, "SQL", None, None]
    model.invoke.return_value = JobRelevanceBatch(decisions=[
        dict(posting_index=i, relevance=labels[i], primary_duty=quotes[i], reason="Duties")
        for i in range(5 if constraints else 4)])
    monkeypatch.setattr(nodes, "relevance_llm", model)
    result = nodes.filter_relevant_jobs_node(dict(
        search_plan=plan, unique_jobs=jobs, raw_jobs=jobs, duplicate_count=0))
    assert jobs[1] in result["relevant_jobs"]
    assert jobs[2] in result["uncertain_jobs"]
    assert result["rejected_jobs"] == [jobs[0], jobs[3]]
    assert (jobs[4] in result["relevant_jobs"]) == (not constraints)


def test_coverage_caps():
    assert confidence(60, 60, 40) == "Medium"
    assert confidence(60, 100, 0) == "Medium"
    assert confidence(60, 150, 0) == "Low"
    assert confidence(100, 100, 0) == "High"