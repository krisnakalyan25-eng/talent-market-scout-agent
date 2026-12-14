from agent.nodes import classify_relevance_batch

import json


plan = {
    "primary_role": "Data Analyst",
    "location": "Bangalore",
    "seniority": None,
    "work_mode": None,
    "title_variants": [
        "Data Analyst",
        "BI Analyst"
    ]
}


jobs = [
    {
        "title": "Data Visualization Analyst",
        "location": "Bangalore",
        "description": (
            "Analyze business data using SQL, "
            "Python and Tableau. Create dashboards "
            "and provide business insights."
        )
    },
    {
        "title": "Java Developer",
        "location": "Bangalore",
        "description": (
            "Develop Spring Boot REST APIs "
            "and backend microservices."
        )
    },
    {
        "title": "Data Management Analyst",
        "location": "Bangalore",
        "description": (
            "Maintain database records, "
            "manage access permissions and "
            "perform administrative tasks."
        )
    },
    {
        "title": "Business Intelligence Analyst",
        "location": "Bangalore",
        "description": (
            "Analyze sales data using SQL "
            "and develop Power BI dashboards."
        )
    }
]


result = classify_relevance_batch(
    jobs,
    plan
)


for index, decision in result.items():

    print("\nJob:", jobs[index]["title"])

    print(
        json.dumps(
            decision,
            indent=2
        )
    )