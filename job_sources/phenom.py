"""Adapter for bounded public Phenom career-site search results."""

import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

from .common import classify_category, concise_summary, plain_text, utc_now


MAX_HTML_BYTES = 4_000_000
DDO_PATTERN = re.compile(
    r"phApp\.ddo\s*=\s*(\{.*?\})\s*;\s*phApp\.", re.DOTALL
)


def _identifier(value):
    result = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", result):
        raise ValueError("invalid Phenom reference number")
    return result


def _base_url(value):
    parsed = urlparse(str(value or "").strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("invalid Phenom career-site URL")
    if parsed.username or parsed.password or parsed.port:
        raise ValueError("invalid Phenom career-site URL")
    return f"https://{parsed.hostname}"


def _fetch_html(url, retries=2):
    request = Request(url, headers={
        "Accept": "text/html,application/xhtml+xml",
        "User-Agent": "PathForge/1.0",
    })
    for attempt in range(max(0, int(retries)) + 1):
        try:
            with urlopen(request, timeout=30) as response:
                payload = response.read(MAX_HTML_BYTES + 1)
                if len(payload) > MAX_HTML_BYTES:
                    raise RuntimeError("Phenom response exceeded the safe size limit")
                return payload.decode("utf-8", "replace")
        except HTTPError as error:
            status_code = error.code
            retryable = status_code in {429, 502, 503, 504}
            error.close()
            if retryable and attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(
                f"HTTP {status_code} returned by {urlparse(url).netloc}"
            ) from error
        except URLError as error:
            raise RuntimeError(
                f"could not reach {urlparse(url).netloc}: {error.reason}"
            ) from error


def _jobs_from_html(html):
    match = DDO_PATTERN.search(html)
    if not match:
        raise ValueError("Phenom search data was not found")
    try:
        ddo = json.loads(match.group(1))
        result = ddo["eagerLoadRefineSearch"]
        jobs = result["data"]["jobs"]
        total = int(result.get("totalHits") or result.get("hits") or len(jobs))
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise ValueError("unexpected Phenom search response format") from error
    if not isinstance(jobs, list):
        raise ValueError("unexpected Phenom search response format")
    return jobs, total


def _slug(value):
    result = re.sub(r"[^a-z0-9]+", "-", plain_text(value).lower()).strip("-")
    return result[:100] or "job"


def fetch_jobs(configuration):
    employer = configuration["employer"].strip()
    base_url = _base_url(configuration["base_url"])
    reference = _identifier(configuration["reference_number"])
    source = str(configuration.get("source_id") or f"Phenom:{reference}")
    page_size = max(1, min(int(configuration.get("page_size", 25)), 50))
    maximum = max(1, min(int(configuration.get("max_jobs", 250)), 1000))
    queries = configuration.get("search_queries") or [""]
    records = []
    seen = set()

    for query in queries:
        for offset in range(0, maximum, page_size):
            parameters = {"from": offset, "s": 1}
            if plain_text(query):
                parameters["keywords"] = plain_text(query)[:100]
            url = f"{base_url}/us/en/search-results?{urlencode(parameters)}"
            jobs, total = _jobs_from_html(_fetch_html(url))
            for job in jobs:
                if not isinstance(job, dict):
                    continue
                external_id = job.get("jobId") or job.get("reqId") or job.get("jobSeqNo")
                title = plain_text(job.get("title"))
                if not external_id or not title or external_id in seen:
                    continue
                if str(job.get("country") or "").lower() not in {
                    "united states", "us", "usa"
                }:
                    continue
                seen.add(external_id)
                location = (
                    plain_text(job.get("cityState"))
                    or plain_text(job.get("cityStateCountry"))
                    or plain_text(job.get("location"))
                    or "Location not listed"
                )
                parser = job.get("ml_job_parser") or {}
                teaser = job.get("descriptionTeaser") or parser.get("descriptionTeaser")
                route_id = job.get("jobSeqNo") or external_id
                source_url = (
                    f"{base_url}/us/en/job/{quote(str(route_id), safe='')}/"
                    f"{quote(_slug(title), safe='-')}"
                )
                records.append({
                    "title": title,
                    "company": employer,
                    "location": location,
                    "description": concise_summary(
                        teaser,
                        f"Official {employer} posting for {title}. See the employer listing for complete requirements.",
                    ),
                    "requirements": None,
                    "preferred_qualifications": None,
                    "experience": plain_text(job.get("experience")) or "See published qualifications",
                    "category": classify_category(title, [job.get("category"), job.get("department")]),
                    "employment_type": plain_text(job.get("type")) or None,
                    "is_remote": "remote" in location.lower(),
                    "salary_min": None,
                    "salary_max": None,
                    "salary_period": None,
                    "source": source,
                    "external_job_id": str(external_id),
                    "source_url": source_url,
                    "posted_at": job.get("postedDate") or job.get("dateCreated"),
                    "expires_at": None,
                    "application_deadline": None,
                    "last_verified_at": utc_now(),
                })
                if len(records) >= maximum:
                    return source, records
            if not jobs or offset + page_size >= total:
                break
    return source, records
