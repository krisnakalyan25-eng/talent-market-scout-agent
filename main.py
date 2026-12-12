
from agent.graph import build_graph


def main():

    graph = build_graph()

    user_request = input(
        "Enter your hiring request: "
    )

    initial_state = {
        "user_request": user_request
    }

    result = graph.invoke(initial_state)

    print("\n--- FINAL GRAPH STATE ---")

    print("Original Request:", result["user_request"])

    print("\nHiring Details:")

    print(
        result["hiring_request"].model_dump_json(
            indent=2
        )
    )

    print("\nStatus:", result["status"])


if __name__ == "__main__":
    main()
