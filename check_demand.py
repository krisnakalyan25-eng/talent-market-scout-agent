
import json

from datetime import datetime, timezone

from agent.analysis import analyze_demand


jobs = [
    {
        "id": "1",
        "title": "Data Analyst",
        "company": "IBM",
        "created": "2026-12-12T10:00:00Z"
    },
    {
        "id": "2",
        "title": "Data Analyst",
        "company": "ibm",
        "created": "2026-12-08T10:00:00Z"
    },
    {
        "id": "3",
        "title": "BI Analyst",
        "company": "Amazon",
        "created": "2026-11-25T10:00:00Z"
    },
    {
        "id": "4",
        "title": "Data Analyst",
        "company": "Cisco",
        "created": "2026-10-30T10:00:00Z"
    },
    {
        "id": "5",
        "title": "BI Analyst",
        "company": "Amazon",
        "created": "2026-09-25T10:00:00Z"
    },
    {
        "id": "6",
        "title": "Data Analyst",
        "company": None,
        "created": None
    }
]


reference_date = datetime(
    2026, 12, 14, 10, 0, 0,
    tzinfo=timezone.utc
)


result = analyze_demand(
    jobs=jobs,
    target_count=10,
    search_window_days=90,
    now=reference_date
)


print("\n--- DEMAND ANALYSIS ---")

print(
    json.dumps(
        result,
        indent=2,
        ensure_ascii=False
    )
)


# --------------------------------
# TEST 1: TOTAL POSTINGS
# --------------------------------

assert result["total_relevant_postings"] == 6

assert result["target_shortfall"] == 4

assert result[
    "target_achievement_percentage"
] == 60.0

print("\nTEST 1 PASSED: Posting counts")


# --------------------------------
# TEST 2: EMPLOYER ANALYSIS
# --------------------------------

assert result["unique_employers"] == 3

assert result["missing_employer_count"] == 1

assert result["top_employers"][0]["name"] == "IBM"

assert result[
    "top_employers"
][0]["posting_count"] == 2

print("TEST 2 PASSED: Employer analysis")


# --------------------------------
# TEST 3: JOB TITLE ANALYSIS
# --------------------------------

assert result["unique_job_titles"] == 2

assert result[
    "top_job_titles"
][0]["posting_count"] == 4

print("TEST 3 PASSED: Job title analysis")


# --------------------------------
# TEST 4: POSTING RECENCY
# --------------------------------

recency = result["posting_recency"]

assert recency["last_7_days"] == 2

assert recency["last_30_days"] == 3

assert recency["last_60_days"] == 4

assert recency["last_90_days"] == 5

assert recency["missing_date_count"] == 1

print("TEST 4 PASSED: Posting recency")


# --------------------------------
# TEST 5: DATA COVERAGE
# --------------------------------

assert result[
    "employer_data_coverage_percentage"
] == 83.33

assert result[
    "date_data_coverage_percentage"
] == 83.33

print("TEST 5 PASSED: Data coverage")


# --------------------------------
# TEST 6: EMPTY DATASET
# --------------------------------

empty_result = analyze_demand(
    jobs=[],
    target_count=100,
    search_window_days=90,
    now=reference_date
)

assert empty_result[
    "total_relevant_postings"
] == 0

assert empty_result["top_employers"] == []

assert empty_result["top_job_titles"] == []

assert empty_result["target_shortfall"] == 100

print("TEST 6 PASSED: Empty dataset")


print("\nAll demand analysis tests passed.")
