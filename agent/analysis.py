import re
import unicodedata
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone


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


def clear_location_match(requested, actual, area=None):
    """Adzuna area is ordered country to locality. Never substitute county for city."""
    aliases = {"bengaluru": "bangalore", "tx": "texas", "usa": "united states",
               "us": "united states", "u.s.": "united states", "uk": "united kingdom"}
    # Display-only fallback when the hierarchy is missing or incomplete.
    known = {"bangalore": ("india", "karnataka", "bangalore urban"),
             "austin": ("united states", "texas", "travis county")}

    def canonical(value):
        token = " ".join(value.casefold().split())
        return aliases.get(token, token)

    left = [canonical(x) for x in requested.split(",")]
    right = [canonical(x) for x in (actual or "").split(",")]
    city = left[0]
    if not city or city != right[0]:
        return False
    path = [canonical(x) for x in (area or [])]
    if path and path[-1] != city:
        return False
    qualifiers = set(left[1:] + right[1:])
    if city in known:
        country, state, district = known[city]
        if path and (path[0] != country or (len(path) > 2 and path[1] != state)):
            return False
        return qualifiers <= {country, state, district}
    if path:
        return qualifiers <= set(path[:-1])
    return left == right


def occupational_match(title, role):
    """Return clear, mismatch or review. Only accept whole occupational titles."""
    role = normalize_text(role)
    # A named product, explicit engineering title and technical specialization.
    segments = re.split(r"\s+[-\u2013\u2014]\s+", (title or "").strip())
    if (role == "software engineer" and len(segments) == 3
            and re.fullmatch(r"[A-Z][\w.]+", segments[0])
            and normalize_text(segments[0]) not in {"manager", "recruiter", "sales", "intern"}
            and normalize_text(segments[-1]) in {"infrastructure", "platform", "backend", "frontend"}):
        title = segments[1]
    title = normalize_text(title)
    if title and title == role:
        return "clear"
    base = re.sub(r"^(?:(?:senior|sr|junior|jr|staff|principal|lead|associate) )+", "", title)
    if role == "software engineer":
        if re.fullmatch(r"(?:software engineering manager|software engineer manager|"
                        r"data engineer|sales engineer|software engineering recruiter)", base):
            return "mismatch"
        if re.fullmatch(r"(?:(?:back ?end|front ?end|full stack) )?"
                        r"software (?:engineer|development engineer|developer)", base):
            return "clear"
    if role == "data analyst" and base == role:
        return "clear"
    return "review"


def supported_duty(quote, description):
    """Compare contiguous whole tokens within the exact text supplied to Gemini."""
    from html import unescape

    def tokens(text):
        clean = unicodedata.normalize("NFKC", unescape(text or "")).casefold()
        return re.findall(r"\w+[+#]*", clean)

    words = tokens(quote)
    return len(words) >= 4 and (
        " " + " ".join(words) + " " in " " + " ".join(tokens(description)) + " "
    )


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
def create_relevance_cache_key(
    job: dict,
    plan: dict
) -> str:

    payload = {
        "source": job.get("source"),
        "id": job.get("id"),
        "title": job.get("title"),
        "location": job.get("location"),
        "description": job.get("description"),
        "location_area": job.get("location_area"),
        "requested_role": plan["primary_role"],
        "requested_location": plan["location"],
        "seniority": plan.get("seniority"),
        "work_mode": plan.get("work_mode"),
        "title_variants": plan["title_variants"]
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()

def calculate_top_values(
    jobs: list[dict],
    field: str,
    limit: int = 10
) -> dict:

    counts = Counter()

    display_names = {}

    missing_count = 0

    unknown_values = {
        "",
        "unknown",
        "not specified",
        "n/a",
        "none",
        "confidential"
    }

    for job in jobs:

        value = job.get(field)

        if not isinstance(value, str):

            missing_count += 1
            continue

        value = " ".join(value.split())

        key = value.casefold()

        if key in unknown_values:

            missing_count += 1
            continue

        counts[key] += 1

        if key not in display_names:

            display_names[key] = value

    total_postings = len(jobs)

    known_count = total_postings - missing_count

    top_values = []

    for key, count in counts.most_common(limit):

        percentage = (
            round(count / total_postings * 100, 2)
            if total_postings
            else 0
        )

        top_values.append({
            "name": display_names[key],
            "posting_count": count,
            "percentage_of_postings": percentage
        })

    return {
        "total_postings": total_postings,
        "known_count": known_count,
        "missing_count": missing_count,
        "unique_count": len(counts),
        "top_values": top_values
    }

def calculate_posting_recency(
    jobs: list[dict],
    now: datetime | None = None
) -> dict:

    if now is None:

        now = datetime.now(timezone.utc)

    if now.tzinfo is None:

        raise ValueError(
            "Reference datetime must include a timezone."
        )

    windows = {
        "last_7_days": 0,
        "last_30_days": 0,
        "last_60_days": 0,
        "last_90_days": 0
    }

    valid_date_count = 0

    missing_date_count = 0

    invalid_date_count = 0

    older_than_90_days = 0

    for job in jobs:

        created = job.get("created")

        if not created:

            missing_date_count += 1
            continue

        try:

            posted_at = datetime.fromisoformat(
                created.replace("Z", "+00:00")
            )

            if posted_at.tzinfo is None:

                posted_at = posted_at.replace(
                    tzinfo=timezone.utc
                )

            age_seconds = (
                now - posted_at
            ).total_seconds()

            age_days = age_seconds / 86400

            if age_days < 0:

                invalid_date_count += 1
                continue

            valid_date_count += 1

            if age_days <= 7:

                windows["last_7_days"] += 1

            if age_days <= 30:

                windows["last_30_days"] += 1

            if age_days <= 60:

                windows["last_60_days"] += 1

            if age_days <= 90:

                windows["last_90_days"] += 1

            else:

                older_than_90_days += 1

        except (ValueError, TypeError, AttributeError):

            invalid_date_count += 1

    return {
        "reference_date": now.isoformat(),
        "total_postings": len(jobs),
        "valid_date_count": valid_date_count,
        "missing_date_count": missing_date_count,
        "invalid_date_count": invalid_date_count,
        "older_than_90_days": older_than_90_days,
        **windows
    }

def analyze_demand(
    jobs: list[dict],
    target_count: int,
    search_window_days: int,
    now: datetime | None = None
) -> dict:

    if target_count <= 0:

        raise ValueError(
            "Target count must be positive."
        )

    total_postings = len(jobs)

    employer_analysis = calculate_top_values(
        jobs,
        field="company",
        limit=10
    )

    title_analysis = calculate_top_values(
        jobs,
        field="title",
        limit=10
    )

    recency_analysis = calculate_posting_recency(
        jobs,
        now=now
    )

    target_achievement = round(
        total_postings / target_count * 100,
        2
    )

    target_shortfall = max(
        0,
        target_count - total_postings
    )

    employer_coverage = round(
        employer_analysis["known_count"]
        / total_postings * 100,
        2
    ) if total_postings else 0

    date_coverage = round(
        recency_analysis["valid_date_count"]
        / total_postings * 100,
        2
    ) if total_postings else 0

    limitations = [
        "Statistics describe collected relevant "
        "job advertisements, not the entire market.",

        "Posting counts do not necessarily equal "
        "the number of open vacancies.",

        "Search results are limited by API coverage "
        "and collection limits."
    ]

    if target_shortfall > 0:

        limitations.append(
            f"Collection target missed by "
            f"{target_shortfall} postings."
        )

    if employer_analysis["missing_count"] > 0:

        limitations.append(
            "Some postings do not identify "
            "their employer."
        )

    if date_coverage < 100 and total_postings:

        limitations.append(
            "Some postings have missing or "
            "invalid creation dates."
        )

    return {
        "total_relevant_postings": total_postings,

        "target_count": target_count,

        "target_achievement_percentage":
            target_achievement,

        "target_shortfall": target_shortfall,

        "search_window_days": search_window_days,

        "unique_employers":
            employer_analysis["unique_count"],

        "unique_job_titles":
            title_analysis["unique_count"],

        "top_employers":
            employer_analysis["top_values"],

        "top_job_titles":
            title_analysis["top_values"],

        "posting_recency":
            recency_analysis,

        "employer_data_coverage_percentage":
            employer_coverage,

        "date_data_coverage_percentage":
            date_coverage,

        "missing_employer_count":
            employer_analysis["missing_count"],

        "limitations": limitations
    }

def analyze_compensation(jobs: list[dict], currency: str) -> dict:
    """Count disclosure separately from comparable, two-sided pay observations."""
    from math import isfinite
    from statistics import median, quantiles

    currency = currency.strip().upper()
    periods = {"annual": "annual", "yearly": "annual", "year": "annual",
               "monthly": "monthly", "month": "monthly",
               "hourly": "hourly", "hour": "hourly"}

    groups = {}
    excluded = Counter()
    disclosed = 0

    def positive(value):
        try:
            return type(value) in (int, float) and isfinite(value) and value > 0
        except OverflowError:
            return False

    for job in jobs:
        low, high = job.get("salary_min"), job.get("salary_max")
        flag = job.get("salary_is_predicted")
        if low is None and high is None:
            excluded["missing_salary"] += 1
            continue
        if flag in (True, 1, "1"):
            excluded["predicted"] += 1
            continue
        if flag not in (False, 0, "0"):
            excluded["unknown_prediction_status"] += 1
            continue
        if any(not positive(v) for v in (low, high) if v is not None):
            excluded["invalid_salary"] += 1
            continue
        if low is not None and high is not None and low > high:
            excluded["reversed_range"] += 1
            continue
        disclosed += 1
        if low is None or high is None:
            excluded["one_sided"] += 1
            continue
        code = str(job.get("currency") or "").strip().upper()
        if code not in {"INR", "USD", "GBP", "AUD", "CAD"} or code != currency:
            excluded["unknown_or_other_currency"] += 1
            continue
        period = periods.get(str(job.get("salary_period")).strip().lower())
        if not period:
            excluded["unknown_period"] += 1
            continue
        groups.setdefault(period, []).append(low + (high - low) / 2)

    total = len(jobs)
    usable = sum(map(len, groups.values()))
    limitations = [
        "Only confirmed non-predicted pay counts as disclosed. One-sided pay counts "
        "toward disclosure only. No currency conversion or annualization.",
        "Percentiles use inclusive linear interpolation within each period."
    ]
    if excluded:
        limitations.append("Excluded observations are counted by first exclusion reason.")
    if not usable:
        limitations.append("No comparable salary ranges. Pay distribution unavailable.")
    summary = {}
    for period, values in groups.items():
        p25 = p75 = band = None
        if len(values) >= 2:
            first, _, third = quantiles(values, n=4, method="inclusive")
            p25, p75 = round(first, 2), round(third, 2)
            band = [p25, p75]
        if len(values) < 5:
            limitations.append(f"Sparse {period} evidence ({len(values)}). "
                               "Quartiles require two observations.")
        summary[period] = {
            "salary_period": period, "currency": currency,
            "observations": len(values), "median": round(median(values), 2),
            "p25": p25, "p75": p75, "middle_50_band": band
        }

    return {
        "total_relevant_postings": total,
        "disclosed_count": disclosed,
        "disclosure_percentage": round(100 * disclosed / total, 2) if total else 0,
        "usable_observations": usable,
        "coverage_percentage": round(100 * usable / total, 2) if total else 0,
        "currency": currency, "by_period": summary,
        "exclusions": dict(excluded), "limitations": limitations
    }
