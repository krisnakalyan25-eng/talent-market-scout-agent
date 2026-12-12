
import json
from uuid import uuid4

from langgraph.types import Command

from agent.graph import build_graph


def main():

    graph = build_graph()

    config = {
        "configurable": {
            "thread_id": str(uuid4())
        }
    }

    user_request = input(
        "Enter your hiring request: "
    )

    initial_state = {
        "user_request": user_request
    }

    result = graph.invoke(
        initial_state,
        config=config
    )

    while result.get("__interrupt__"):

        interrupt_data = result[
            "__interrupt__"
        ][0].value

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

    print("\n--- FINAL GRAPH STATE ---")

    print(
        "Original Request:",
        result["user_request"]
    )

    print("\nHiring Details:")

    print(
        json.dumps(
            result["hiring_request"],
            indent=2,
            ensure_ascii=False
        )
    )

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

    print("\nStatus:", result["status"])

    if result.get("search_plan"):

        print("\nSearch Plan:")

        print(
            json.dumps(
                result["search_plan"],
                indent=2,
                ensure_ascii=False
            )
        )


if __name__ == "__main__":
    main()
