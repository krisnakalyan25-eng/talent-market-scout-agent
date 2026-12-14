import time
from langchain_core.tools import tool
import requests

from config import ADZUNA_APP_ID, ADZUNA_APP_KEY


BASE_URL = "https://api.adzuna.com/v1/api"

SUPPORTED_COUNTRIES = {
    "in": "INR",
    "us": "USD",
    "gb": "GBP",
    "ca": "CAD",
    "au": "AUD"
}

MAX_API_ATTEMPTS = 3

RETRYABLE_STATUS_CODES = {
    500,
    502,
    503,
    504
}


def request_with_retry(
    url: str,
    params: dict
):

    for attempt in range(
        1,
        MAX_API_ATTEMPTS + 1
    ):

        try:

            response = requests.get(
                url,
                params=params,
                timeout=30
            )

        except (
            requests.exceptions.Timeout,
            requests.exceptions.ConnectionError
        ):

            if attempt == MAX_API_ATTEMPTS:

                raise RuntimeError(
                    "Adzuna connection failed "
                    "after 3 attempts."
                ) from None

            wait_time = 2 ** attempt

            print(
                f"Connection failed. "
                f"Retrying in {wait_time} seconds..."
            )

            time.sleep(wait_time)

            continue

        except requests.exceptions.RequestException:

            raise RuntimeError(
                "Adzuna request failed."
            ) from None

        print(
            f"Adzuna HTTP status: "
            f"{response.status_code} "
            f"(attempt {attempt}/{MAX_API_ATTEMPTS})"
        )

        if (
            response.status_code
            in RETRYABLE_STATUS_CODES
            and attempt < MAX_API_ATTEMPTS
        ):

            wait_time = 2 ** attempt

            print(
                f"Temporary server error. "
                f"Retrying in {wait_time} seconds..."
            )

            time.sleep(wait_time)

            continue

        return response

    raise RuntimeError(
        "Adzuna request failed after retries."
    )


def fetch_jobs(
    role: str,
    location: str,
    country: str,
    page: int = 1,
    results_per_page: int = 20,
    max_days_old: int = 30
) -> dict:

    if not ADZUNA_APP_ID or not ADZUNA_APP_KEY:
        raise ValueError(
            "Adzuna API credentials are missing."
        )

    if country not in SUPPORTED_COUNTRIES:
        raise ValueError("Unsupported country.")

    if not role.strip() or not location.strip():
        raise ValueError("Role and location are required.")

    if page < 1:
        raise ValueError("Page must be at least 1.")

    if not 1 <= results_per_page <= 50:
        raise ValueError(
            "Results per page must be between 1 and 50."
        )

    if max_days_old < 1:
        raise ValueError("Posting age must be positive.")

    url = f"{BASE_URL}/jobs/{country}/search/{page}"

    params = {
        "app_id": ADZUNA_APP_ID,
        "app_key": ADZUNA_APP_KEY,
        "what": role,
        "where": location,
        "results_per_page": results_per_page,
        "max_days_old": max_days_old,
        "content-type": "application/json"
    }

    try:

        response = request_with_retry(
                url,
                params
            )
    except requests.exceptions.Timeout:

        raise RuntimeError(
            "Adzuna API request timed out."
        ) from None

    except requests.exceptions.RequestException:

        raise RuntimeError(
            "Could not connect to Adzuna API."
        ) from None

    if response.status_code in (401, 403):
        raise RuntimeError(
            "Adzuna authentication or access failed."
        )

    if response.status_code == 429:
        raise RuntimeError(
            "Adzuna API rate limit reached."
        )

    if response.status_code >= 500:
        raise RuntimeError(
            "Adzuna server is temporarily unavailable."
        )

    if not response.ok:
        raise RuntimeError(
            f"Adzuna API error: {response.status_code}"
        )

    try:
        data = response.json()
    except ValueError:
        raise RuntimeError(
            "Adzuna returned invalid JSON."
        ) from None

    if not isinstance(data, dict):
        raise RuntimeError("Unexpected API response.")

    if not isinstance(data.get("results"), list):
        raise RuntimeError("Missing job results.")

    jobs = []

    def display_name(value):
        name = value.get("display_name") if isinstance(value, dict) else None
        return name if isinstance(name, str) else None

    for job in data["results"]:
        if not isinstance(job, dict) or not isinstance(job.get("title"), str):
            continue
        if not job["title"].strip():
            continue
        location_data = job.get("location")
        area = location_data.get("area") if isinstance(location_data, dict) else None
        jobs.append({
            "location_area": area if isinstance(area, list) and all(
                isinstance(part, str) and part.strip() for part in area) else [],
            "id": job.get("id") if isinstance(job.get("id"), (str, int)) else None,
            "title": job["title"],
            "company": display_name(job.get("company")),
            "location": display_name(job.get("location")),
            "description": job.get("description") if isinstance(job.get("description"), str) else "",
            "salary_period": job.get("salary_period"),
            "salary_min": job.get("salary_min"),
            "salary_max": job.get("salary_max"),
            "salary_is_predicted": job.get(
                "salary_is_predicted"
            ),
            "currency": job.get("currency", SUPPORTED_COUNTRIES[country]),
            "created": job.get("created"),
            "url": job.get("redirect_url"),
            "contract_type": job.get("contract_type"),
            "source": "Adzuna"
        })

    if data["results"] and not jobs:
        raise RuntimeError("No valid records in Adzuna response.")

    return {
        "role": role,
        "location": location,
        "country": country,
        "page": page,
        "total_available": data.get("count"),
        "retrieved_count": len(jobs),
        "jobs": jobs
    }

@tool
def search_jobs(
    role: str,
    location: str,
    country: str,
    page: int = 1,
    results_per_page: int = 10,
    max_days_old: int = 30
) -> dict:
    """
    Search real job advertisements using Adzuna.

    Args:
        role: Job title or search keyword.
        location: City or geographic region.
        country: Country code, such as in, us, gb, ca or au.
        page: Search results page number.
        results_per_page: Number of jobs per page.
        max_days_old: Maximum age of job postings.

    Returns:
        Job postings and search metadata.
    """

    try:

        result = fetch_jobs(
            role=role,
            location=location,
            country=country,
            page=page,
            results_per_page=results_per_page,
            max_days_old=max_days_old
        )

        return {
            "success": True,
            **result
        }

    except (ValueError, RuntimeError) as error:

        return {
            "success": False,
            "error": str(error),
            "retrieved_count": 0,
            "jobs": []
        }
