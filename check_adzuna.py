
import json

from agent.tools import fetch_jobs


def main():

    print("Testing Adzuna Jobs API...\n")

    country = input("Country code (in/us): ").strip().lower()

    role = input("Job role: ").strip()

    location = input("Location: ").strip()

    try:

        result = fetch_jobs(
            role=role,
            location=location,
            country=country,
            page=1,
            results_per_page=10,
            max_days_old=30
        )

        print("\n--- SEARCH RESULTS ---")

        print("Role:", result["role"])
        print("Location:", result["location"])

        print(
            "Total available:",
            result["total_available"]
        )

        print(
            "Retrieved jobs:",
            result["retrieved_count"]
        )

        for index, job in enumerate(
            result["jobs"], start=1
        ):

            print(f"\n--- Job {index} ---")

            print(
                json.dumps(
                    job,
                    indent=2,
                    ensure_ascii=False
                )
            )

    except (ValueError, RuntimeError) as error:

        print("\nError:", error)


if __name__ == "__main__":
    main()
