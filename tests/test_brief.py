import json
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from agent.analysis import analyze_compensation, analyze_demand
from agent.report import (MarketBrief, SkillBatch, analyze_skills, build_brief,
                          write_brief)


def test_skills_across_batches():
    model = Mock()
    batches = []

    def extract(messages):
        rows = json.loads(messages[-1].content)
        batches.append(rows)
        if len(batches) == 1:
            return {"postings": [{"index": 0, "skills": ["SQL"]}] * len(rows)}
        return SkillBatch(postings=[dict(index=i, skills=["JS", "JavaScript", "js",
                                                          "AWS", "Amazon Web Services",
                                                          "Java", "Python"])
                                     for i, _ in reversed(rows)])

    model.with_structured_output.return_value.invoke.side_effect = extract
    jobs = [{"description": "JS JavaScript AWS Amazon Web Services"}] * 205
    jobs.insert(2, {})
    result = analyze_skills(jobs, model)
    assert len(batches) == 22 and max(map(len, batches)) == 10
    assert batches[0] == batches[1]
    assert result["counts"] == {"javascript": 205, "aws": 205}
    assert result["analyzed_indices"] == [i for i in range(206) if i != 2]
    assert result["failed"] == 0 and result["missing"] == 1
    assert result["coverage_pct"] == 99.51


def test_failed_batch_does_not_drop_later_jobs():
    model = Mock()
    model.with_structured_output.return_value.invoke.side_effect = [
        None, {"postings": []}, {"postings": [{"index": 10, "skills": ["SQL"]}]}]
    result = analyze_skills([{"description": "SQL"}] * 11, model)
    assert result["failed_indices"] == list(range(10))
    assert result["analyzed"] == 1 and result["counts"] == {"sql": 1}


@pytest.mark.parametrize("n,period,confidence,rating", [
    (0, None, "Low", "Competitive"), (5, "annual", "Low", "Competitive"),
    (35, None, "Medium", "Favourable"), (100, "hourly", "High", "Hard to fill")])
def test_brief(tmp_path, n, period, confidence, rating):
    days = 90 if n == 35 else 30
    jobs = [dict(title="Analyst", company=str(i), salary_min=30, salary_max=50,
                 salary_is_predicted="0", currency="GBP", salary_period=period)
            for i in range(n)]
    state = dict(search_plan=dict(primary_role="Analyst", title_variants=["Analyst"],
                                  location="London", max_days_old=30),
                 relevant_jobs=jobs, status="collection_completed", collection_stop_reason="Done",
                 demand_analysis=analyze_demand(jobs, 100, days),
                 compensation_analysis=analyze_compensation(jobs, "GBP"))
    model = Mock()
    model.with_structured_output.return_value.invoke.side_effect = [
        dict(title="Invented", lead_skills=[], emphasis="scope"),
        dict(title="Analyst", lead_skills=[], emphasis="scope")]
    brief = build_brief(state, model)
    assert brief.summary.count(".") == 2
    assert brief.insights[0].confidence == confidence
    assert brief.hiring_outlook.rating == rating
    assert brief.recommendations.suggested_title == "Analyst"
    assert brief.recommendations.period == period
    assert brief.recommendations.salary_band == ((40, 40) if period else None)
    if not period:
        assert "Unavailable" in brief.recommendations.salary_status
    if n:
        assert brief.run_notes.synthesis.startswith("Gemini")
        assert len(brief.run_notes.llm_failures) == 1
    write_brief(brief, tmp_path)
    data = json.loads((tmp_path / "brief.json").read_text(encoding="utf-8"))
    md = (tmp_path / "brief.md").read_text(encoding="utf-8")
    for section in ("Summary", "Insights", "Recommendations", "Hiring outlook", "Run notes"):
        assert "## " + section in md and section.lower().replace(" ", "_") in data
    for insight in data["insights"]:
        assert insight["finding"] in md
    assert data["run_notes"]["timestamp_utc"] in md
    data["insights"][0]["supporting_postings"] += 1
    with pytest.raises(ValidationError):
        MarketBrief.model_validate(data)