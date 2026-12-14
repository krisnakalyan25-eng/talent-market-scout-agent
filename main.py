import argparse
from pathlib import Path
from agent.nodes import llm
from agent.report import MarketBrief, write_brief

import json
from uuid import uuid4

from langgraph.types import Command
from agent.graph import build_graph


def approval_input(payload):
    print(json.dumps(payload["plan"], indent=2, ensure_ascii=False))
    if payload["error"]:
        print(payload["error"])
    choice = input("Approve, edit or cancel? [a/e/c] ").strip().lower()
    action = {"a": "approve", "e": "edit", "c": "cancel"}.get(choice, choice)
    if action != "edit":
        return {"action": action}
    edits = {}
    titles = input("Titles separated by commas (blank keeps current): ").strip()
    if titles:
        edits["title_variants"] = [t.strip() for t in titles.split(",")]
    for field in ("max_days_old", "target_count", "results_per_page"):
        value = input(f"{field} (blank keeps current): ").strip()
        if value:
            edits[field] = int(value) if value.isdecimal() and len(value) <= 4 else value
    return {"action": "edit", "edits": edits}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--auto-approve", action="store_true", help="Accept the proposed plan without editing")
    parser.add_argument("--request", help="Hiring request instead of interactive input")
    args = parser.parse_args()

    if llm is None:
        print("Configure GOOGLE_API_KEY and GEMINI_MODEL before running the CLI.")
        return
    graph = build_graph()

    config = {
        "configurable": {
            "thread_id": str(uuid4())
        }
    }

    # --------------------------------
    # 1. HIRING INTAKE
    # --------------------------------

    user_request = (args.request if args.request is not None else input(
        "Enter your hiring request: "
    )).strip()

    if not user_request:
        print("Hiring request cannot be empty.")
        return

    initial_state = {
        "user_request": user_request, "auto_approve": args.auto_approve
    }

    result = graph.invoke(
        initial_state,
        config=config
    )

    # --------------------------------
    # 2. CLARIFICATION AND PLAN APPROVAL
    # --------------------------------

    while result.get("__interrupt__"):

        interrupt_data = result[
            "__interrupt__"
        ][0].value

        if interrupt_data["type"] == "plan_approval":
            result = graph.invoke(Command(resume=approval_input(interrupt_data)), config=config)
            continue
        questions = interrupt_data["questions"]

        print("\n--- CLARIFICATION REQUIRED ---")

        answers = []

        for index, question in enumerate(
            questions, start=1
        ):

            print(f"\n{index}. {question}")

            answer = input("Your answer: ")

            answers.append(answer.strip())

        result = graph.invoke(
            Command(resume=answers),
            config=config
        )

    # --------------------------------
    # 3. FINAL HIRING DETAILS
    # --------------------------------

    print("\n--- FINAL GRAPH STATE ---")

    print(
        "Original Request:",
        result.get("user_request")
    )

    print("\nHiring Details:")

    print(
        json.dumps(
            result.get("hiring_request", {}),
            indent=2,
            ensure_ascii=False
        )
    )

    # --------------------------------
    # 4. CLARIFICATION HISTORY
    # --------------------------------

    print("\nClarification History:")

    for item in result.get(
        "clarification_history", []
    ):

        for question, answer in zip(
            item["questions"],
            item["answers"]
        ):

            print("Question:", question)
            print("Answer:", answer)

    print(
        "\nClarification Attempts:",
        result.get("clarification_attempts", 0)
    )

    print(
        "Assumptions:",
        result.get("assumptions", [])
    )

    print("\nStatus:", result.get("status"))

    # --------------------------------
    # 5. JOB SEARCH RESULTS
    # --------------------------------

    if "raw_jobs" in result:

        raw_jobs = result["raw_jobs"]

        print("\n--- JOB SEARCH RESULTS ---")

        print(
            "Total raw postings:",
            len(raw_jobs)
        )

        print("\nSearch Metadata:")

        for metadata in result.get(
            "search_metadata", []
        ):

            print(
                json.dumps(
                    metadata,
                    indent=2,
                    ensure_ascii=False
                )
            )

        print("\nSample Job Postings:")

        for index, job in enumerate(
            raw_jobs[:5],
            start=1
        ):

            print(f"\nJob {index}")

            print("Title:", job.get("title"))
            print("Company:", job.get("company"))
            print("Location:", job.get("location"))
            print("Currency:", job.get("currency"))
            print("Salary Min:", job.get("salary_min"))
            print("Salary Max:", job.get("salary_max"))

    else:

        print("\nNo raw job postings found.")

    # --------------------------------
    # PAGINATION DETAILS
    # --------------------------------

    if "pagination_requests" in result:

        print("\n--- PAGINATION DETAILS ---")

        print(
            "Additional page requests:",
            result.get("pagination_requests", 0)
        )

        print(
            "Pagination completed:",
            result.get("pagination_completed")
        )

        print(
            "Stop reason:",
            result.get("pagination_stop_reason")
        )

    # --------------------------------
    # 6. DATA PROCESSING RESULTS
    # --------------------------------

    if result.get("processing_summary"):

        print("\n--- FINAL DATA PROCESSING RESULTS ---")

        print(
            json.dumps(
                result["processing_summary"],
                indent=2,
                ensure_ascii=False
            )
        )

    # --------------------------------
    # RELEVANT JOBS
    # --------------------------------

    print("\n--- SAMPLE RELEVANT JOBS ---")

    for index, job in enumerate(
        result.get("relevant_jobs", [])[:10],
        start=1
    ):

        print(f"\nJob {index}")

        print("Title:", job.get("title"))
        print("Company:", job.get("company"))
        print("Location:", job.get("location"))

    # --------------------------------
    # REJECTED JOBS
    # --------------------------------

    print("\n--- SAMPLE REJECTED JOBS ---")

    for job in result.get(
        "rejected_jobs", []
    )[:5]:

        print(
            job.get("title"),
            "-",
            job.get("company")
        )

    # --------------------------------
    # UNCERTAIN JOBS
    # --------------------------------

    print("\n--- SAMPLE UNCERTAIN JOBS ---")

    for job in result.get(
        "uncertain_jobs", []
    )[:5]:

        print(
            job.get("title"),
            "-",
            job.get("company")
        )

    # --------------------------------
    # LLM RELEVANCE DECISIONS
    # --------------------------------

    print("\n--- LLM RELEVANCE DECISIONS ---")

    llm_decisions = [
        decision
        for decision in result.get(
            "relevance_decisions", []
        )
        if decision.get("method") == "llm"
    ]

    for decision in llm_decisions[:10]:

        print(
            json.dumps(
                decision,
                indent=2,
                ensure_ascii=False
            )
        )

    # --------------------------------
    # RELEVANCE ERRORS
    # --------------------------------

    if result.get("relevance_errors"):

        print("\n--- RELEVANCE ERRORS ---")

        for error in result["relevance_errors"]:

            print(error)

    # --------------------------------
    # 7. SEARCH ERRORS
    # --------------------------------

    if result.get("search_errors"):

        print("\n--- SEARCH ERRORS ---")

        for error in result["search_errors"]:

            print("-", error)
    if result.get("collection_completed"):

        print("\n--- FINAL COLLECTION STATUS ---")

        print(
            "Broadening attempts:",
            result.get("broadening_attempts", 0)
        )

        print(
            "Final search window:",
            result.get(
                "active_search_days",
                result["search_plan"]["max_days_old"]
            )
        )

        print(
            "Relevant postings:",
            result.get("relevant_count", 0)
        )

        print(
            "Stop reason:",
            result.get("collection_stop_reason")
        )

        print("\n--- BROADENING HISTORY ---")

        for item in result.get(
            "broadening_history", []
        ):

            print(
                json.dumps(
                    item,
                    indent=2,
                    ensure_ascii=False
                )
            )
    # --------------------------------
    # 8. SEARCH PLAN
    # --------------------------------


    if result.get("market_brief"):
        destination = Path("reports") / config["configurable"]["thread_id"]
        write_brief(MarketBrief.model_validate(result["market_brief"]), destination)
        print("Market brief saved in", destination)

    for key in ("demand_analysis", "compensation_analysis"):
        if key in result:
            print("\n---", key.replace("_", " ").upper(), "---")
            print(json.dumps(result[key], indent=2, ensure_ascii=False))

    if result.get("search_plan"):

        print("\n--- SEARCH PLAN ---")

        print(
            json.dumps(
                result["search_plan"],
                indent=2,
                ensure_ascii=False
            )
        )


if __name__ == "__main__":
    main()
