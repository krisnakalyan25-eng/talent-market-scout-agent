from agent.analysis import (
    deduplicate_jobs,
    filter_relevant_jobs
)


jobs = [
    {
        "id": "101",
        "title": "Data Analyst",
        "company": "IBM",
        "location": "Bangalore",
        "source": "Adzuna"
    },
    {
        "id": "101",
        "title": "Data Analyst",
        "company": "IBM",
        "location": "Bangalore",
        "source": "Adzuna"
    },
    {
        "id": "102",
        "title": "Senior Data Analyst",
        "company": "Amazon",
        "location": "Bangalore",
        "source": "Adzuna"
    },
    {
        "id": "103",
        "title": "Java Developer",
        "company": "Infosys",
        "location": "Bangalore",
        "source": "Adzuna"
    },
    {
        "id": "104",
        "title": "BI Analyst",
        "company": "Microsoft",
        "location": "Bangalore",
        "source": "Adzuna"
    }
]


unique_jobs, duplicate_count = (
    deduplicate_jobs(jobs)
)

relevant_jobs, rejected_jobs = (
    filter_relevant_jobs(
        unique_jobs,
        ["Data Analyst", "BI Analyst"]
    )
)


print("Raw jobs:", len(jobs))

print("Duplicates removed:", duplicate_count)

print("Unique jobs:", len(unique_jobs))

print("Irrelevant jobs:", len(rejected_jobs))

print("Relevant jobs:", len(relevant_jobs))


print("\n--- RELEVANT JOBS ---")

for job in relevant_jobs:

    print(
        job["title"],
        "-",
        job["company"]
    )


assert duplicate_count == 1
assert len(unique_jobs) == 4
assert len(rejected_jobs) == 1
assert len(relevant_jobs) == 3

print("\nAll assertions passed.")