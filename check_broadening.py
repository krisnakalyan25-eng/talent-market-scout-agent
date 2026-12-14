
from agent.graph import route_after_filtering


test_cases = [
    (
        "Target reached",
        {
            "target_reached": True,
            "broadening_attempts": 0
        },
        "finalize_collection"
    ),
    (
        "First broadening",
        {
            "target_reached": False,
            "broadening_attempts": 0
        },
        "broaden_search"
    ),
    (
        "Second broadening",
        {
            "target_reached": False,
            "broadening_attempts": 1
        },
        "broaden_search"
    ),
    (
        "Maximum attempts reached",
        {
            "target_reached": False,
            "broadening_attempts": 2
        },
        "finalize_collection"
    ),
    (
        "Rate limit reached",
        {
            "target_reached": False,
            "broadening_attempts": 0,
            "search_errors": [
                "Adzuna API rate limit reached."
            ]
        },
        "finalize_collection"
    ),
    (
        "Authentication failure",
        {
            "target_reached": False,
            "search_errors": [
                "Adzuna authentication or access failed."
            ]
        },
        "finalize_collection"
    ),
    (
        "Zero relevant jobs",
        {
            "target_reached": False,
            "relevant_count": 0,
            "broadening_attempts": 0
        },
        "broaden_search"
    )
]


for name, state, expected in test_cases:

    actual = route_after_filtering(state)

    assert actual == expected, (
        f"{name}: Expected {expected}, got {actual}"
    )

    print(f"PASSED: {name}")


print("\nAll broadening routing tests passed.")
