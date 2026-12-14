
from unittest.mock import patch

from agent.nodes import filter_relevant_jobs_node


plan = {
    "primary_role": "Data Analyst",
    "location": "Bangalore",
    "title_variants": [
        "Data Analyst",
        "BI Analyst"
    ],
    "seniority": None,
    "work_mode": None,
    "target_count": 100
}


job1 = {
    "id": "101",
    "title": "Data Visualization Analyst",
    "location": "Bangalore",
    "description": "Analyze data and build dashboards.",
    "source": "Adzuna"
}


job2 = {
    "id": "102",
    "title": "Business Intelligence Analyst",
    "location": "Bangalore",
    "description": "Analyze sales data using SQL.",
    "source": "Adzuna"
}


state = {
    "search_plan": plan,
    "raw_jobs": [job1],
    "unique_jobs": [job1],
    "duplicate_count": 0
}


with patch(
    "agent.nodes.classify_relevance_batch"
) as mock_llm:

    mock_llm.return_value = {
        0: {
            "relevance": "relevant",
            "reason": "Matching analytical duties."
        }
    }

    print("\nTEST 1: Initial classification")

    first_result = filter_relevant_jobs_node(
        state
    )

    assert first_result["relevant_count"] == 1

    assert first_result["relevance_cache_hits"] == 0

    assert first_result["relevance_cache_misses"] == 1

    assert mock_llm.call_count == 1

    print("TEST 1 PASSED")


    print("\nTEST 2: Reuse cached classification")

    state.update(first_result)

    second_result = filter_relevant_jobs_node(
        state
    )

    assert second_result["relevant_count"] == 1

    assert second_result["relevance_cache_hits"] == 1

    assert second_result["relevance_cache_misses"] == 0

    assert mock_llm.call_count == 1

    print("TEST 2 PASSED")


    print("\nTEST 3: New job after broadening")

    state.update(second_result)

    state["raw_jobs"] = [job1, job2]

    state["unique_jobs"] = [job1, job2]

    third_result = filter_relevant_jobs_node(
        state
    )

    assert third_result["relevant_count"] == 2

    assert third_result["relevance_cache_hits"] == 1

    assert third_result["relevance_cache_misses"] == 1

    assert mock_llm.call_count == 2

    assert mock_llm.call_args.args[0] == [job2]

    print("TEST 3 PASSED")


print("\nAll caching tests passed.")
