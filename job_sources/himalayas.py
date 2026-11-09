"""Adapter for U.S.-eligible remote jobs from the Himalayas public API."""

import os
from datetime import datetime, timezone
from urllib.parse import urlencode

from .common import (
    classify_category,
    concise_summary,
    extract_qualification_text,
    fetch_json,
    plain_text,
    utc_now,
)


API_ROOT = "https://himalayas.app/jobs/api/search"
SALARY_PERIODS = {
    "hourly": "hour",
    "daily": "day",
    "weekly": "week",
    "fortnightly": "fortnight",
    "monthly": "month",
    "annual": "year",
}


def _date_from_timestamp(value):
    if value in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(
            float(value), tz=timezone.utc
        ).date().isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _restriction_names(job):
    names = []
    for restriction in job.get("locationRestrictions") or []:
        if isinstance(restriction, dict):
            value = restriction.get("name") or restriction.get("alpha2")
        else:
            value = restriction
        name = plain_text(value)
        if name and name not in names:
            names.append(name)
    return names


def fetch_jobs(configuration):
    """Fetch a bounded set of remote roles open to workers in the U.S."""
    maximum = max(1, min(int(configuration.get("max_jobs", 300)), 500))
    pages = max(1, min(int(configuration.get("pages", 15)), 25))
    country = str(configuration.get("country") or "US").strip().upper()
    if country != "US":
        raise ValueError("Himalayas is configured for U.S. catalog coverage only")

    api_key = os.getenv("HIMALAYAS_API_KEY", "").strip()
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else None
    source = "Himalayas"
    records = []
    seen_ids = set()

    for page in range(1, pages + 1):
        query = urlencode({
            "country": country,
            "sort": "recent",
            "page": page,
        })
        payload = fetch_json(f"{API_ROOT}?{query}", headers=headers)
        jobs = payload.get("jobs") or []
        if not jobs:
            break
        added_this_page = 0
        for job in jobs:
            external_id = str(job.get("guid") or "").strip()
            application_link = str(job.get("applicationLink") or "").strip()
            title = plain_text(job.get("title"))
            company = plain_text(job.get("companyName"))
            if (
                not external_id
                or external_id in seen_ids
                or not application_link.startswith("https://")
                or not title
                or not company
            ):
                continue
            seen_ids.add(external_id)
            restrictions = _restriction_names(job)
            location = (
                "Remote — " + ", ".join(restrictions)
                if restrictions else "Remote — Worldwide"
            )
            description_html = job.get("description") or job.get("excerpt")
            requirements = extract_qualification_text(description_html)
            platform_notice = (
                "Platform access notice: You must be 18 to use Himalayas "
                "services. This is a platform rule, not an employer-stated "
                "hiring minimum."
            )
            requirements = " ".join(
                value for value in (platform_notice, requirements) if value
            )
            salary_period = SALARY_PERIODS.get(
                str(job.get("salaryPeriod") or "").strip().lower()
            )
            records.append({
                "title": title,
                "company": company,
                "location": location,
                "description": concise_summary(
                    description_html,
                    f"Remote {title} opportunity from {company}.",
                ),
                "requirements": requirements,
                "preferred_qualifications": None,
                "experience": "Remote-only listing · " + (plain_text(
                    ", ".join(job.get("seniority") or [])
                    if isinstance(job.get("seniority"), list)
                    else job.get("seniority")
                ) or "See original listing requirements"),
                "category": classify_category(
                    title,
                    (job.get("categories") or [])
                    + (job.get("parentCategories") or []),
                ),
                "employment_type": plain_text(job.get("employmentType")) or None,
                "is_remote": True,
                "salary_min": job.get("minSalary"),
                "salary_max": job.get("maxSalary"),
                "salary_period": salary_period,
                "source": source,
                "external_job_id": external_id,
                "source_url": application_link,
                "posted_at": _date_from_timestamp(job.get("pubDate")),
                "expires_at": _date_from_timestamp(job.get("expiryDate")),
                "application_deadline": _date_from_timestamp(job.get("expiryDate")),
                "last_verified_at": utc_now(),
            })
            added_this_page += 1
            if len(records) >= maximum:
                return source, records
        if added_this_page == 0:
            break
    return source, records
