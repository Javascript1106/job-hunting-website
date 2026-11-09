"""Adapter for employer-direct U.S. listings from Job Opportunities API."""

import os
from urllib.parse import urlencode

from .common import classify_category, concise_summary, extract_qualification_text, fetch_json, plain_text, utc_now

API_ROOT = "https://api.jobopportunitiesapi.org"
EMPLOYMENT_TYPES = {value: value for value in ("Full-time", "Part-time", "Contract", "Temporary", "Internship")}
REMOTE_LABELS = {"on_site": "On-site", "hybrid": "Hybrid", "remote": "Remote"}


def _location(job):
    city, region = plain_text(job.get("city")), plain_text(job.get("region"))
    if city and region:
        return f"{city}, {region}"
    return plain_text(job.get("location")) or ", ".join(value for value in (city, region) if value) or "United States"


def _pay(job):
    minimum, maximum = job.get("salary_min"), job.get("salary_max")
    if minimum is None:
        return None
    amount = f"{minimum:g}" if isinstance(minimum, (int, float)) else str(minimum)
    if maximum is not None and maximum != minimum:
        high = f"{maximum:g}" if isinstance(maximum, (int, float)) else str(maximum)
        amount = f"{amount}–{high}"
    period = plain_text(job.get("salary_period"))
    currency = plain_text(job.get("salary_currency"))
    return " ".join(value for value in (currency, amount + (f"/{period}" if period else "")) if value)


def _fetch_page(api_key, parameters):
    return fetch_json(
        f"{API_ROOT}/v1/jobs?{urlencode(parameters)}",
        headers={"Authorization": f"Bearer {api_key}"},
    )


def fetch_jobs(configuration):
    """Fetch a quota-aware, geographically varied batch of on-site U.S. jobs."""
    api_key = os.getenv("JOB_OPPORTUNITIES_API_KEY", "").strip()
    if not api_key:
        raise ValueError("JOB_OPPORTUNITIES_API_KEY is not configured")
    headers = {"Authorization": f"Bearer {api_key}"}
    account = fetch_json(f"{API_ROOT}/v1/me", headers=headers)
    monthly_limit = int(account.get("records_limit_month") or 0)
    monthly_used = int(account.get("records_used_month") or 0)
    reserve = max(0, int(configuration.get("monthly_reserve", 100)))
    maximum = max(1, min(int(configuration.get("max_records_per_sync", 100)), 200))
    budget = min(maximum, max(0, monthly_limit - monthly_used - reserve))
    if budget <= 0:
        raise RuntimeError("Job Opportunities API monthly safety reserve reached; no records were requested")

    batches = configuration.get("state_batches") or [
        {"states": "UT", "records": 40},
        {"states": "CA,AZ,NV", "records": 25},
        {"states": "ID,CO", "records": 20},
        {"states": "OR,WA,NM,MT,WY", "records": 15},
    ]
    source, records, seen_ids = "Job Opportunities API", [], set()
    delivered = 0
    for batch in batches:
        if delivered >= budget:
            break
        requested = min(max(1, int(batch.get("records", 1))), 50, budget - delivered)
        payload = _fetch_page(api_key, {
            "country": "US", "country_confidence": "high",
            "state": str(batch.get("states") or "UT"),
            "include_description": "true", "limit": requested,
        })
        page_jobs = payload.get("data") or []
        delivered += len(page_jobs)
        for job in page_jobs:
            external_id = str(job.get("id") or "").strip()
            title, company = plain_text(job.get("title")), plain_text(job.get("company"))
            application_url = str(job.get("apply_url") or job.get("canonical_url") or "").strip()
            source_url = str(job.get("canonical_url") or application_url).strip()
            if (job.get("remote") == "remote" or not external_id or external_id in seen_ids
                    or not title or not company or not application_url):
                continue
            seen_ids.add(external_id)
            description = job.get("description")
            employment_type = EMPLOYMENT_TYPES.get(job.get("employment_type"))
            remote = job.get("remote")
            verified_at = job.get("last_verified_at") or utc_now()
            salary_min = job.get("salary_min")
            salary_max = job.get("salary_max")
            if salary_min is not None and salary_max is None:
                salary_max = salary_min
            records.append({
                "title": title, "company": company, "location": _location(job), "pay": _pay(job),
                "description": concise_summary(description, f"View the employer's posting for details about this {title} role."),
                "requirements": extract_qualification_text(description), "preferred_qualifications": None,
                "schedule": employment_type or REMOTE_LABELS.get(remote),
                "experience": plain_text(job.get("seniority")) or "See original listing requirements",
                "category": classify_category(title, [job.get("category")]),
                "application_method": "Apply on employer site", "application_url": application_url,
                "employer_id": None, "status": "active", "source": source,
                "external_job_id": external_id, "source_url": source_url,
                "posted_at": job.get("posted_at") or job.get("first_seen_at"),
                "expires_at": job.get("expires_at"), "application_deadline": job.get("expires_at"),
                "last_verified_at": verified_at, "employment_type": employment_type,
                "is_remote": remote == "remote", "salary_min": salary_min,
                "salary_max": salary_max, "salary_period": job.get("salary_period"),
                "verification_status": "verified", "link_status": "active", "last_link_checked_at": verified_at,
            })
    return source, records
