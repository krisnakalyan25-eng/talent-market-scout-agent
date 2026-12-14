import re
import unicodedata


def normalize_text(value: str | None) -> str:

    if not value:
        return ""

    value = unicodedata.normalize(
        "NFKC", str(value)
    )

    value = value.casefold().strip()

    value = re.sub(
        r"[^\w\s]",
        " ",
        value
    )

    value = re.sub(
        r"\s+",
        " ",
        value
    )

    return value.strip()

def deduplicate_jobs(
    jobs: list[dict]
) -> tuple[list[dict], int]:

    unique_jobs = []

    seen_ids = set()
    seen_fingerprints = set()

    duplicate_count = 0

    for job in jobs:

        job_id = job.get("id")

        source = normalize_text(
            job.get("source")
        )

        title = normalize_text(
            job.get("title")
        )

        company = normalize_text(
            job.get("company")
        )

        location = normalize_text(
            job.get("location")
        )

        description = normalize_text(
            job.get("description")
        )

        id_key = (
            source,
            str(job_id)
        ) if job_id is not None else None

        fingerprint = (
            title,
            company,
            location,
            description
        )

        valid_fingerprint = (
            bool(title)
            and bool(company)
            and bool(location)
            and len(description) >= 80
        )

        duplicate_id = (
            id_key is not None
            and id_key in seen_ids
        )

        duplicate_content = (
            valid_fingerprint
            and fingerprint in seen_fingerprints
        )

        if duplicate_id or duplicate_content:

            duplicate_count += 1

            continue

        unique_jobs.append(job)

        if id_key is not None:

            seen_ids.add(id_key)

        if valid_fingerprint:

            seen_fingerprints.add(
                fingerprint
            )

    return unique_jobs, duplicate_count
def filter_relevant_jobs(
    jobs: list[dict],
    title_variants: list[str]
) -> tuple[list[dict], list[dict]]:

    relevant_jobs = []
    rejected_jobs = []

    normalized_variants = [
        normalize_text(title)
        for title in title_variants
        if normalize_text(title)
    ]

    for job in jobs:

        job_title = normalize_text(
            job.get("title")
        )

        is_relevant = any(
            re.search(
                r"\b" + re.escape(variant) + r"\b",
                job_title
            )
            for variant in normalized_variants
        )

        if is_relevant:

            relevant_jobs.append(job)

        else:

            rejected_jobs.append(job)

    return relevant_jobs, rejected_jobs