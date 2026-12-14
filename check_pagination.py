
from unittest.mock import patch

from agent.nodes import paginate_jobs_node


def create_jobs(start, count):

    return [
        {
            "id": str(index),
            "title": "Data Analyst",
            "location": "Bangalore"
        }
        for index in range(start, start + count)
    ]


state = {
    "search_plan": {
        "primary_role": "Data Analyst",
        "location": "Bangalore",
        "country": "in",
        "results_per_page": 50,
        "target_count": 100,
        "max_days_old": 30
    },

    "raw_jobs": create_jobs(1, 50),

    "search_metadata": [
        {
            "role": "Data Analyst",
            "page": 1,
            "total_available": 200,
            "retrieved_count": 50
        }
    ],

    "search_errors": [],
    "tool_results": []
}


with patch(
    "agent.nodes.search_jobs"
) as mock_search:

    mock_search.invoke.side_effect = [
        {
            "success": True,
            "jobs": create_jobs(51, 50),
            "total_available": 200
        },
        {
            "success": True,
            "jobs": create_jobs(101, 50),
            "total_available": 200
        }
    ]

    result = paginate_jobs_node(state)

    assert len(result["raw_jobs"]) == 150

    assert result["pagination_requests"] == 2

    assert len(result["search_metadata"]) == 3

    assert len(result["tool_results"]) == 2

    assert len(result["search_errors"]) == 0

    assert mock_search.invoke.call_count == 2

    assert [
        item["page"]
        for item in result["search_metadata"]
    ] == [1, 2, 3]

    assert len({
        job["id"]
        for job in result["raw_jobs"]
    }) == 150

    print("\nPagination test passed.")

    print("Initial jobs: 50")

    print("Additional jobs: 100")

    print("Final raw jobs: 150")

    print(
        "Mock API calls:",
        mock_search.invoke.call_count
    )
