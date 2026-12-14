from unittest.mock import Mock

from agent.analysis import analyze_compensation, analyze_demand
from agent.report import analyze_skills, build_brief, merge_skills


def extract(jobs, *lists):
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = {
        "postings": [dict(index=i, skills=labels) for i, labels in enumerate(lists)]}
    return analyze_skills(jobs, model)


def test_titles_and_technical_terms():
    labels = ["Senior Software Engineer", "Software Engineer", "Lead Software Engineer",
              "Staff Software Engineer - AI", "Python", "TypeScript", "C++", ".NET",
              "Full stack development", "Software architecture", "Software engineering",
              "C", "Java", "JS", "JavaScript"]
    jobs = [{"description": ", ".join(labels[:-3]) + " and JS, JavaScript."},
            {"description": "No explicit tools."}]
    result = extract(jobs, labels, [])
    assert result["counts"] == dict.fromkeys([
        "python", "typescript", "c", "c++", ".net", "full stack development",
        "software architecture", "software engineering", "javascript"], 1)
    assert extract([dict(description="C++")], ["C", "C++"])["counts"] == {"c++": 1}
    assert result["coverage_pct"] == 100 and result["skill_coverage_pct"] == 50
    assert result["empty_responses"] == 1 and result["filtered_empty"] == 0


def test_aliases_and_separate_technologies():
    names = ["Node.js", "NodeJS", "C#", "ASP.NET", "Java", "TypeScript", "TS",
             "React", "React Native", "Full-stack development", "Full stack development"]
    result = extract([dict(description=", ".join(names))], names + ["JS", "C", ".NET", "Python"])
    assert result["counts"] == dict.fromkeys([
        "nodejs", "c#", "asp.net", "java", "typescript", "react", "react native",
        "full stack development"], 1)
    assert extract([dict(description="Node.js")], ["JS"])["counts"] == {}


def test_empty_skill_evidence_and_synthesis():
    jobs = [dict(title="Product Owner", company="Acme",
                 description="Senior Product Owner at Acme. Apply now. " + " " * 2000 + "Python")] * 10
    labels = ["Senior", "Product Owner", "Acme", "Apply now", "Python"]
    skills = extract(jobs[:2], labels, [])
    assert skills["filtered_empty"] == skills["empty_responses"] == 1
    assert skills["truncated"] == 2 and not skills["counts"]
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = dict(
        title="Analyst", lead_skills=["senior software engineer"], emphasis="skills")
    state = dict(search_plan=dict(primary_role="Analyst", title_variants=["Analyst"],
                                  location="London", max_days_old=30),
                 relevant_jobs=jobs, status="collection_completed", collection_stop_reason="Done",
                 demand_analysis=analyze_demand(jobs, 100, 30),
                 compensation_analysis=analyze_compensation(jobs, "GBP"),
                 skills_analysis=extract(jobs, *([labels] * 10)))
    brief = build_brief(state, model)
    assert not brief.skills and not brief.recommendations.lead_skills
    insight = next(i for i in brief.insights if i.category == "Skills")
    assert insight.supporting_postings == 0 and insight.confidence == "Low"


def test_worker_replay_and_order():
    first = dict(batch_id=0, mentions={0: ["sql", "sql"]}, failed=[], errors=[])
    second = dict(batch_id=1, mentions={1: ["sql", "python"]}, failed=[], errors=[])
    jobs = [dict(description="SQL Python")] * 2
    result = merge_skills(jobs, [second, first, second])
    assert result == merge_skills(jobs, [first, second])
    assert result["counts"] == {"sql": 2, "python": 1}
    assert result["with_skills"] == 2
