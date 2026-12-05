"""Server-side filtering and ranking for public PathForge job discovery."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable


SEARCH_SYNONYMS = {
    "developer": ("developer", "engineer", "programmer", "software"),
    "programmer": ("programmer", "developer", "engineer", "software"),
    "cashier": ("cashier", "checkout", "front end", "guest advocate"),
    "restaurant": ("restaurant", "food service", "crew member", "team member", "server", "cook", "barista"),
    "warehouse": ("warehouse", "fulfillment", "picker", "packer", "material handler", "stocking"),
    "remote": ("remote", "work from home"),
    "receptionist": ("receptionist", "front desk", "administrative assistant"),
    "support": ("support", "customer service", "customer care", "help desk"),
    "sales": ("sales", "account executive", "business development"),
    "healthcare": ("healthcare", "medical", "clinical", "patient care"),
    "marketing": ("marketing", "content", "brand", "communications"),
}
IGNORED_SEARCH_TERMS = {"job", "jobs", "role", "roles", "position", "positions", "work"}
NON_US_MARKERS = (
    "canada", "united kingdom", "australia", "india", "germany", "france",
    "mexico", "ireland", "singapore", "philippines", "south africa",
)
US_MARKERS = (
    "united states", "u.s.", "usa", "nationwide", "remote - us", "remote, us",
)
US_STATE_CODES = {
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi", "id",
    "il", "in", "ia", "ks", "ky", "la", "me", "md", "ma", "mi", "mn", "ms",
    "mo", "mt", "ne", "nv", "nh", "nj", "nm", "ny", "nc", "nd", "oh", "ok",
    "or", "pa", "ri", "sc", "sd", "tn", "tx", "ut", "vt", "va", "wa", "wv",
    "wi", "wy", "dc",
}
US_STATE_NAMES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey",
    "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina",
    "south dakota", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "west virginia", "wisconsin", "wyoming", "district of columbia",
}
US_STATE_NAME_TO_CODE = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
    "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}
CANADA_MARKERS = ("canada", "canadian", "remote - ca", "remote, ca")
CANADA_PROVINCE_CODES = {
    "ab", "bc", "mb", "nb", "nl", "ns", "nt", "nu", "on", "pe",
    "qc", "sk", "yt",
}
CANADA_PROVINCE_NAMES = {
    "alberta", "british columbia", "manitoba", "new brunswick",
    "newfoundland and labrador", "nova scotia", "northwest territories",
    "nunavut", "ontario", "prince edward island", "quebec",
    "saskatchewan", "yukon",
}


def _text(value: Any) -> str:
    return str(value or "").strip().lower()


def _parse_date(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=parsed.tzinfo or timezone.utc)
    except ValueError:
        return None


def _search_concepts(query: str) -> list[tuple[str, ...]]:
    terms = re.sub(r"[^a-z0-9+#.\-]+", " ", query.lower()).split()
    return [SEARCH_SYNONYMS.get(term, (term,)) for term in terms if term not in IGNORED_SEARCH_TERMS]


def _search_fields(job: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        _text(job.get("title")),
        _text(job.get("company")),
        _text(job.get("category")),
        " ".join(_text(job.get(field)) for field in ("description", "requirements", "preferred_qualifications")),
    )


def _matches_query(job: dict[str, Any], query: str, query_mode: str = "broad") -> bool:
    concepts = _search_concepts(query)
    if not concepts:
        return True
    fields = _search_fields(job)
    combined = " ".join(fields[:3] if query_mode == "strict" else fields)
    return all(any(term in combined for term in alternatives) for alternatives in concepts)


def _employment_type(value: Any) -> str:
    normalized = re.sub(r"[\s_]+", "-", _text(value))
    if normalized in {"full-time", "fulltime"}:
        return "full-time"
    if normalized in {"part-time", "parttime", "12-39-hours-per-week"}:
        return "part-time"
    return ""


def _work_setting(job: dict[str, Any]) -> str:
    combined = " ".join(_text(job.get(field)) for field in ("title", "location", "description", "requirements"))
    if re.search(r"\bhybrid\b|partly remote|remote and (?:in[- ]?office|on[- ]?site)", combined):
        return "hybrid"
    location = _text(job.get("location"))
    explicit_offices = bool(re.search(r"\boffice\b|(?:^|[;/])\s*[^;/,]+,\s*(?:[a-z]{2}|[a-z ]+)(?:$|[;/])", location))
    remote_evidence = bool(re.search(r"\b(?:fully remote|100% remote|remote role|work remotely|remote within|remote[- ]eligible)\b", combined))
    if job.get("is_remote") == 1 and (remote_evidence or not explicit_offices):
        return "remote"
    if job.get("is_remote") == 0:
        return "onsite"
    return ""


def _experience_group(job: dict[str, Any]) -> str:
    stated = _text(job.get("experience"))
    title = _text(job.get("title"))
    details = " ".join(_text(job.get(field)) for field in ("title", "experience", "requirements", "description"))
    credential_barrier = bool(re.search(
        r"\b(?:professional (?:license|licensure)|licensed|active [a-z ]+ license|registered (?:nurse|pharmacist)|physician|anesthesiologist|attorney|accountant|medical degree|juris doctor|ph\.?d\.?|doctorate|master'?s degree|required certification|board certified|security clearance|cdl|[2-9]\+? years?|two or more years|three or more years)\b",
        details,
    ))
    if credential_barrier:
        return "experienced"
    if re.search(r"entry|no experience", stated):
        return "entry-level"
    if "experienced" in stated:
        return "experienced"
    if re.search(r"\b(?:intern(?:ship)?|apprentice|trainee|junior|entry[ -]?level|student|no experience|crew member|team member|cashier|customer service rep(?:resentative)?|pizza maker)\b", details):
        return "entry-level"
    if re.search(r"\b(?:senior|sr\.?|manager|supervisor|director|lead|principal|chief|engineer|analyst|specialist|consultant|architect|physician|anesthesiologist|attorney|counsel|accountant|registered|licensed|certification required|bachelor'?s|master'?s|doctorate|[1-9]\+? years?|one or more years|two or more years)\b", details):
        return "experienced"
    if re.search(r"see (?:published|official) (?:qualifications|eligibility requirements)", stated) and not re.search(r"\b(?:assistant|associate|aide|support|representative|coordinator)\b", title):
        return "experienced"
    return ""


def _first_job_ready(job: dict[str, Any]) -> bool:
    """Require starter-role evidence and reject career-entry credentials."""
    title = _text(job.get("title"))
    details = " ".join(_text(job.get(field)) for field in ("title", "experience", "requirements", "description"))
    blocked = re.search(
        r"\b(?:licensed|licensure|professional license|registered (?:nurse|pharmacist)|medical degree|juris doctor|ph\.?d\.?|doctorate|master'?s degree|bachelor'?s degree required|required certification|board certified|security clearance|cdl|[2-9]\+? years?|two or more years|three or more years|senior|sr\.?|staff|principal|lead|manager|supervisor|director|chief)\b",
        details,
    )
    if blocked:
        return False
    positive = re.search(
        r"\b(?:no (?:prior )?experience|experience (?:is )?not required|training provided|will train|first job|entry[ -]?level|crew member|team member|cashier|barista|host|hostess|busser|dishwasher|cart attendant|store associate|retail associate|sales associate|guest advocate|customer service rep(?:resentative)?|recreation aide|camp counselor|lifeguard|apprentice|trainee)\b",
        details,
    )
    return bool(positive) and not re.search(r"\b(?:engineer|physician|anesthesiologist|attorney|counsel|accountant|scientist)\b", title)


def _minimum_age(job: dict[str, Any]) -> int | None:
    if _text(job.get("source")) == "himalayas":
        return 18
    details = " ".join(str(job.get(field) or "") for field in ("description", "requirements"))
    explicit = re.findall(
        r"\b(?:minimum age stated by employer:|minimum age(?: is|:)?)\s*(1[4-9]|2[01])\b",
        details,
        re.I,
    )
    phrased = re.findall(
        r"\b(?:at least|must be)\s*(1[4-9]|2[01])\s*(?:years? old|years?(?: of)? age)\b",
        details,
        re.I,
    )
    matches = explicit + phrased
    return min(map(int, matches)) if matches else None


def age_eligibility(job: dict[str, Any]) -> dict[str, Any]:
    """Describe age evidence without presenting a title-based guess as fact."""
    if _text(job.get("source")) == "himalayas":
        return {
            "minimum_age": 18,
            "age_eligibility": "confirmed_18_plus",
            "age_label": "Himalayas access is 18+ · Platform rule",
            "age_evidence": "Source platform terms, not employer hiring criteria",
        }
    minimum = _minimum_age(job)
    if minimum is not None:
        if minimum <= 15:
            category = "confirmed_14_15"
        elif minimum <= 17:
            category = "confirmed_16_17"
        else:
            category = "confirmed_18_plus"
        return {
            "minimum_age": minimum,
            "age_eligibility": category,
            "age_label": f"Minimum age {minimum}+ · Confirmed",
            "age_evidence": "Employer posting",
        }
    if _teen_friendly(job):
        return {
            "minimum_age": None,
            "age_eligibility": "possible_teen_fit",
            "age_label": "Possible teen fit · Age not stated",
            "age_evidence": "Role characteristics only",
        }
    return {
        "minimum_age": None,
        "age_eligibility": "unknown",
        "age_label": None,
        "age_evidence": "No minimum age found",
    }


def _teen_friendly(job: dict[str, Any]) -> bool:
    title = _text(job.get("title"))
    details = " ".join(_text(job.get(field)) for field in ("title", "description", "requirements", "experience"))
    clearly_allows = bool(re.search(r"\b(?:age 14|age 15|age 16|age 17|14 years old|15 years old|16 years old|17 years old|teen(?:ager)?s? welcome|high school student)\b", details))
    starter_role = bool(re.search(r"\b(?:cashier|crew member|team member|counter attendant|food service|host|hostess|busser|dishwasher|barista|ice cream|grocery|cart attendant|store associate|retail associate|sales associate|stock(?:er|ing)?|guest advocate|park attendant|recreation aide|lifeguard|camp counselor|tutor|pet sitter|dog walker|babysitter)\b", title))
    adult_only = bool(re.search(r"\b(?:must be (?:18|19|20|21)|(?:18|19|20|21)\+|at least (?:18|19|20|21)|bachelor'?s|master'?s|doctorate|professional license|driver'?s license|cdl|security clearance|armed|alcohol|bartender|forklift|heavy machinery|[2-9]\+? years?|two or more years|three or more years)\b", details))
    senior_role = bool(re.search(r"\b(?:senior|sr\.?|manager|supervisor|director|engineer|registered|licensed|lead|principal|specialist|executive|accountant|analyst|technician)\b", title))
    return not adult_only and not senior_role and (
        (_minimum_age(job) or 100) <= 17
        or clearly_allows
        or (starter_role and _experience_group(job) == "entry-level")
    )


def _matches_age(job: dict[str, Any], selected: str) -> bool:
    if selected == "all":
        return True
    if selected == "teen":
        return _teen_friendly(job)
    minimum = _minimum_age(job)
    if selected == "age-14":
        return minimum == 14
    if selected == "age-15":
        return minimum == 15
    if selected == "age-16-17":
        return minimum is not None and 16 <= minimum <= 17
    return minimum is not None and minimum >= 18


def _is_us_location(value: Any) -> bool:
    location = _text(value)
    if not location:
        return False
    if any(marker in location for marker in US_MARKERS):
        return True
    if any(marker in location for marker in CANADA_MARKERS):
        return False
    state_codes = "|".join(sorted(US_STATE_CODES))
    return bool(re.search(rf",\s*(?:{state_codes})(?:\b|$)", location)) or any(
        name in location for name in US_STATE_NAMES
    )


def us_state_codes(value: Any) -> set[str]:
    """Extract explicit U.S. state or District of Columbia locations."""
    location = _text(value)
    found = {
        code.upper()
        for code in re.findall(
            rf"(?:^|[,;/]\s*)({'|'.join(sorted(US_STATE_CODES))})(?:\b|$)",
            location,
        )
    }
    district_location = bool(re.search(
        r"\b(?:washington,?\s*d\.?c\.?|district of columbia)\b",
        location,
    ))
    if district_location:
        found.add("DC")
    for name, code in US_STATE_NAME_TO_CODE.items():
        if name == "washington" and district_location:
            continue
        for match in re.finditer(rf"\b{re.escape(name)}\b", location):
            following_code = re.match(r",\s*([a-z]{2})\b", location[match.end():])
            if following_code:
                abbreviation = following_code.group(1)
                if abbreviation in US_STATE_CODES and abbreviation.upper() != code:
                    continue
            found.add(code)
            break
    return found


def _matches_location(job_location: Any, selected_location: Any, exact: bool = False) -> bool:
    """Match place text while treating U.S. state names and codes as aliases."""
    job_text = _text(job_location)
    selected_text = _text(selected_location)
    if not selected_text:
        return True

    state_code = US_STATE_NAME_TO_CODE.get(selected_text)
    if selected_text in US_STATE_CODES:
        state_code = selected_text.upper()
    if state_code:
        return state_code in us_state_codes(job_text)

    city, separator, state = selected_text.rpartition(",")
    state = state.strip()
    city_state_code = US_STATE_NAME_TO_CODE.get(state)
    if state in US_STATE_CODES:
        city_state_code = state.upper()
    if separator and city.strip() and city_state_code:
        state_names = [
            re.escape(name) for name, code in US_STATE_NAME_TO_CODE.items()
            if code == city_state_code
        ]
        aliases = "|".join([city_state_code.lower(), *state_names])
        return bool(re.search(
            rf"\b{re.escape(city.strip())}\s*,\s*(?:{aliases})\b", job_text
        ))

    if exact:
        components = [part.strip() for part in re.split(r"[;/]", job_text)]
        return any(
            component == selected_text or component.startswith(f"{selected_text},")
            for component in components
        )
    return selected_text in job_text


def _is_canada_location(value: Any) -> bool:
    location = _text(value)
    if not location:
        return False
    if any(marker in location for marker in CANADA_MARKERS):
        return True
    province_codes = "|".join(sorted(CANADA_PROVINCE_CODES))
    return bool(re.search(rf",\s*(?:{province_codes})(?:\b|$)", location)) or any(
        name in location for name in CANADA_PROVINCE_NAMES
    )


def is_us_or_canada_location(value: Any) -> bool:
    """Return whether a listing explicitly includes a U.S. or Canadian location."""
    return _is_us_location(value) or _is_canada_location(value)


def _has_pay(job: dict[str, Any]) -> bool:
    return bool(
        job.get("salary_min") is not None
        and job.get("salary_max") is not None
        and _text(job.get("salary_period"))
    ) or _text(job.get("pay")) not in {"", "not listed"}


ACCOMMODATION_PATTERN = re.compile(
    r"\b(?:reasonable\s+accommodations?|disability\s+accommodations?|"
    r"accommodations?\s+(?:during|for|throughout|in)\s+(?:the\s+)?"
    r"(?:application|interview|hiring|recruit(?:ing|ment)|selection)\s+process|"
    r"request\s+(?:an?\s+)?accommodations?|need\s+(?:an?\s+)?"
    r"accommodations?\s+to\s+(?:apply|participate|complete)|"
    r"alternative\s+(?:method|way)\s+(?:of|to)\s+appl(?:y|ication))\b",
    re.I,
)


def has_accommodation_information(job: dict[str, Any]) -> bool:
    """Detect explicit application or hiring accommodation language."""
    details = " ".join(
        str(job.get(field) or "")
        for field in (
            "description", "requirements", "preferred_qualifications",
        )
    )
    return bool(ACCOMMODATION_PATTERN.search(details))


def application_features(job: dict[str, Any]) -> dict[str, bool]:
    """Return only application attributes explicitly supported by the listing."""
    details = " ".join(
        str(job.get(field) or "")
        for field in (
            "description", "requirements", "preferred_qualifications",
        )
    )
    no_cover_letter = bool(re.search(
        r"\b(?:no\s+cover\s+letter\s+(?:is\s+)?required|"
        r"cover\s+letter\s+(?:is\s+)?(?:not\s+required|optional)|"
        r"do\s+not\s+(?:include|submit|send)\s+(?:a\s+)?cover\s+letter|"
        r"resume\s+only)\b",
        details,
        re.I,
    ))
    accommodation_contact = has_accommodation_information(job) and bool(re.search(
        r"\b(?:contact|email|call|reach\s+out|notify|let\s+us\s+know)\b",
        details,
        re.I,
    ))
    additional_steps = bool(re.search(
        r"\b(?:skills?\s+assessment|written\s+assessment|coding\s+exercise|"
        r"take[- ]home\s+(?:test|exercise|assignment)|work\s+sample|"
        r"portfolio\s+(?:is\s+)?required|professional\s+references?\s+required|"
        r"background\s+check|drug\s+(?:test|screen))\b",
        details,
        re.I,
    ))
    return {
        "direct_apply": job.get("application_method") == "pathforge",
        "no_cover_letter": no_cover_letter,
        "accommodation_contact": accommodation_contact,
        "additional_steps": additional_steps,
    }


def _quality_score(job: dict[str, Any]) -> int:
    checks = (
        _has_pay(job),
        bool(_employment_type(job.get("employment_type") or job.get("schedule"))),
        job.get("is_remote") in {0, 1},
        bool(_text(job.get("requirements"))),
        bool(job.get("application_deadline") or job.get("expires_at")),
        bool(job.get("source_url") or job.get("application_url")),
        bool(job.get("last_verified_at")),
    )
    return sum(checks)


def _relevance(job: dict[str, Any], query: str, location: str) -> tuple[int, list[str]]:
    title, company, category, details = _search_fields(job)
    normalized_query = query.strip().lower()
    score = 0
    reasons: list[str] = []
    if re.search(r"\bcustomer (?:support|service)\b", normalized_query) and re.search(r"\bcustomer (?:service|support) (?:rep(?:resentative)?|associate|agent)\b", title):
        score += 50
        reasons.append("Customer-service role match")
    if re.search(r"\bsoftware (?:developer|programmer|engineer)\b", normalized_query) and re.search(r"\bsoftware (?:developer|programmer|engineer)\b", title):
        score += 40
        reasons.append("Software role match")
    if normalized_query and title == normalized_query:
        score += 80
        reasons.append("Exact job-title match")
    elif normalized_query and normalized_query in title:
        score += 55
        reasons.append("Strong job-title match")
    title_matches = 0
    for alternatives in _search_concepts(query):
        if any(term in title for term in alternatives):
            title_matches += 1
        elif any(term in company for term in alternatives):
            score += 12
        elif any(term in category for term in alternatives):
            score += 8
        elif any(term in details for term in alternatives):
            score += 2
    if title_matches:
        score += title_matches * 18
        reasons.append(f"{title_matches} search term{'s' if title_matches != 1 else ''} matched the title")
    if location and location in _text(job.get("location")):
        score += 18
        reasons.append("Location match")
    posted = _parse_date(job.get("posted_at") or job.get("created_at"))
    if posted:
        age_days = max(0, (datetime.now(timezone.utc) - posted.astimezone(timezone.utc)).total_seconds() / 86400)
        if age_days <= 7:
            score += 10
            reasons.append("Posted recently")
        elif age_days <= 30:
            score += 5
    if job.get("verification_status") == "verified":
        score += 7
    if _has_pay(job):
        score += 3
    return score, reasons[:3]


def _pay_value(job: dict[str, Any]) -> float:
    raw = job.get("salary_max") if job.get("salary_max") is not None else job.get("salary_min")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return -1
    return value * 2080 if job.get("salary_period") == "hour" else value


def _minimum_annual_pay(job: dict[str, Any]) -> float:
    try:
        value = float(job.get("salary_min"))
    except (TypeError, ValueError):
        return -1
    period = _text(job.get("salary_period"))
    if period in {"hour", "hourly", "hr"}:
        return value * 2080
    if period in {"month", "monthly"}:
        return value * 12
    if period in {"week", "weekly"}:
        return value * 52
    return value


def _remote_eligibility(job: dict[str, Any]) -> str:
    if _work_setting(job) != "remote":
        return "not-remote"
    location = _text(job.get("location"))
    if re.search(r"\b(?:worldwide|anywhere|global|all countries)\b", location):
        return "anywhere"
    if _is_us_location(location):
        return "us"
    return "restricted"


EXCLUSION_PATTERNS = {
    "senior": ("title", re.compile(r"\b(?:senior|sr\.?|staff|principal|lead|manager|director|head|chief|vp|vice president)\b", re.I)),
    "staffing": ("all", re.compile(r"\b(?:staffing agency|staffing firm|recruiting agency|recruitment agency|third[- ]party recruiter)\b", re.I)),
    "commission": ("all", re.compile(r"\b(?:commission[- ]only|100% commission|commission based|independent contractor|1099)\b", re.I)),
    "clearance": ("all", re.compile(r"\b(?:security clearance|secret clearance|top secret|ts/sci)\b", re.I)),
    "unpaid": ("all", re.compile(r"\b(?:unpaid|volunteer position|no compensation)\b", re.I)),
}


def _matches_exclusions(job: dict[str, Any], exclusions: set[str], excluded_terms: list[str]) -> bool:
    title = str(job.get("title") or "")
    combined = " ".join(str(job.get(field) or "") for field in (
        "title", "company", "description", "requirements", "preferred_qualifications"
    ))
    lowered = combined.lower()
    if any(term in lowered for term in excluded_terms):
        return True
    for name in exclusions:
        definition = EXCLUSION_PATTERNS.get(name)
        if definition and definition[1].search(title if definition[0] == "title" else combined):
            return True
    return False


def _duplicate_key(job: dict[str, Any]) -> str:
    return "|".join(re.sub(r"[^a-z0-9]+", " ", _text(job.get(field))).strip() for field in ("title", "company", "location"))


def _group_duplicates(jobs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for original in jobs:
        job = dict(original)
        key = _duplicate_key(job)
        existing = groups.get(key)
        if existing is None:
            job.update(duplicate_count=1, alternate_sources=[])
            groups[key] = job
            continue
        existing["duplicate_count"] += 1
        source = job.get("source") or job.get("company")
        if source and source not in existing["alternate_sources"]:
            existing["alternate_sources"].append(source)
        if not existing.get("source_url") and job.get("source_url"):
            count, sources = existing["duplicate_count"], existing["alternate_sources"]
            existing.clear()
            existing.update(job, duplicate_count=count, alternate_sources=sources)
    return list(groups.values())


def _diversify_employers(jobs: list[dict[str, Any]], window: int = 30) -> list[dict[str, Any]]:
    """Diversify broad recommendations by employer and U.S. state near the top."""
    if len(jobs) < 3:
        return jobs
    remaining = list(jobs)
    diversified = []
    employer_counts: dict[str, int] = {}
    state_counts: dict[str, int] = {}
    target = min(window, len(remaining))
    while remaining and len(diversified) < target:
        preferred_index = next(
            (
                index for index, job in enumerate(remaining)
                if employer_counts.get(_text(job.get("company")), 0) < 1
                and all(state_counts.get(state, 0) < 2 for state in (us_state_codes(job.get("location")) or {""}))
            ),
            next((index for index, job in enumerate(remaining) if employer_counts.get(_text(job.get("company")), 0) < 2), 0),
        )
        job = remaining.pop(preferred_index)
        employer = _text(job.get("company"))
        employer_counts[employer] = employer_counts.get(employer, 0) + 1
        for state in us_state_codes(job.get("location")) or {""}:
            state_counts[state] = state_counts.get(state, 0) + 1
        diversified.append(job)
    return diversified + remaining


def _balance_career_stages(jobs: list[dict[str, Any]], window: int = 30) -> list[dict[str, Any]]:
    """Keep an empty-query landing page from becoming a wall of senior roles."""
    starter = [job for job in jobs if _first_job_ready(job)]
    experienced = [job for job in jobs if _experience_group(job) == "experienced"]
    classified = {id(job) for job in starter + experienced}
    other = [job for job in jobs if id(job) not in classified]
    balanced: list[dict[str, Any]] = []
    while len(balanced) < min(window, len(jobs)) and any((starter, other, experienced)):
        for group in (starter, other, experienced):
            if group and len(balanced) < min(window, len(jobs)):
                balanced.append(group.pop(0))
    selected = {id(job) for job in balanced}
    return balanced + [job for job in jobs if id(job) not in selected]


def discover_jobs(jobs: Iterable[dict[str, Any]], *, query: str = "", query_mode: str = "broad", location: str = "", location_scope: str = "us", location_mode: str = "nearby", category: str = "all", employment_type: str = "all", remote: str = "all", remote_eligibility: str = "all", experience: str = "all", age_fit: str = "all", date_posted: str = "all", listing_quality: str = "all", application_feature: str = "all", minimum_pay: float = 0, exclusions: str = "", exclude_terms: str = "", sort: str = "recommended") -> list[dict[str, Any]]:
    """Apply the public job-search rules and return grouped, ranked results."""
    normalized_location = _text(location)
    cutoff_days = int(date_posted) if date_posted.isdigit() else None
    selected_exclusions = {value for value in exclusions.split(",") if value in EXCLUSION_PATTERNS}
    excluded_terms = [term.strip().lower() for term in exclude_terms.split(",") if term.strip()]
    now = datetime.now(timezone.utc)
    matches = []
    for job in jobs:
        if not _matches_query(job, query, query_mode):
            continue
        if normalized_location:
            job_location = _text(job.get("location"))
            if not _matches_location(
                job_location,
                normalized_location,
                exact=location_mode == "exact",
            ):
                continue
        if location_scope == "us" and not _is_us_location(job.get("location")):
            continue
        if category != "all" and job.get("category") != category:
            continue
        if employment_type != "all" and _employment_type(job.get("employment_type") or job.get("schedule")) != employment_type:
            continue
        if remote != "all" and _work_setting(job) != remote:
            continue
        eligibility = _remote_eligibility(job)
        if remote_eligibility == "us" and eligibility not in {"us", "anywhere"}:
            continue
        if remote_eligibility == "anywhere" and eligibility != "anywhere":
            continue
        if experience == "first-job" and not _first_job_ready(job):
            continue
        if experience not in {"all", "first-job"} and _experience_group(job) != experience:
            continue
        if not _matches_age(job, age_fit):
            continue
        if cutoff_days is not None:
            posted = _parse_date(job.get("posted_at") or job.get("created_at"))
            if posted is None or (now - posted.astimezone(timezone.utc)).total_seconds() > cutoff_days * 86400:
                continue
        quality = _quality_score(job)
        if listing_quality == "pay" and not _has_pay(job):
            continue
        if listing_quality == "deadline" and not (job.get("application_deadline") or job.get("expires_at")):
            continue
        if listing_quality == "accommodation" and not has_accommodation_information(job):
            continue
        if listing_quality == "complete" and quality < 6:
            continue
        features = application_features(job)
        if application_feature != "all" and not features.get(application_feature, False):
            continue
        if minimum_pay > 0 and _minimum_annual_pay(job) < minimum_pay:
            continue
        if _matches_exclusions(job, selected_exclusions, excluded_terms):
            continue
        matches.append(job)

    grouped = _group_duplicates(matches)
    employer_totals: dict[str, int] = {}
    for job in grouped:
        employer = _text(job.get("company"))
        employer_totals[employer] = employer_totals.get(employer, 0) + 1
    for job in grouped:
        job["employer_result_count"] = employer_totals.get(_text(job.get("company")), 1)
    for job in grouped:
        score, reasons = _relevance(job, query, normalized_location)
        job["_relevanceScore"] = score
        job["_relevanceReasons"] = reasons
    if sort == "newest":
        grouped.sort(key=lambda job: _parse_date(job.get("posted_at") or job.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    elif sort == "pay-high":
        grouped.sort(key=_pay_value, reverse=True)
    elif sort == "verified":
        grouped.sort(key=lambda job: (_quality_score(job), job["_relevanceScore"]), reverse=True)
    else:
        grouped.sort(key=lambda job: (job["_relevanceScore"], _parse_date(job.get("posted_at") or job.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
        if age_fit in {"teen", "age-14", "age-15", "age-16-17"}:
            grouped.sort(key=lambda job: _minimum_age(job) is not None, reverse=True)
        if not query.strip():
            if experience == "all" and age_fit == "all":
                grouped = _balance_career_stages(grouped)
            grouped = _diversify_employers(grouped)
    return grouped


def compact_job(job: dict[str, Any]) -> dict[str, Any]:
    """Trim long card text; full text remains available from /jobs/{id}."""
    compact = dict(job)
    compact["work_setting"] = _work_setting(job) or "not-specified"
    compact["pay_evidence"] = "Listed by employer" if _has_pay(job) else None
    compact["accommodation_info"] = has_accommodation_information(job)
    compact.update(application_features(job))
    for field in ("description", "requirements", "preferred_qualifications"):
        value = str(compact.get(field) or "")
        if len(value) > 240:
            shortened = value[:240].rsplit(" ", 1)[0].rstrip()
            compact[field] = f"{shortened}…"
            compact["details_truncated"] = True
    return compact
