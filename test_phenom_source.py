"""Contract tests for bounded public Phenom career-site results."""

import json
import unittest
from unittest.mock import patch

from job_sources import phenom


def page(jobs, total=None):
    payload = {
        "eagerLoadRefineSearch": {
            "hits": len(jobs),
            "totalHits": len(jobs) if total is None else total,
            "data": {"jobs": jobs},
        }
    }
    return f"<script>phApp.ddo = {json.dumps(payload)}; phApp.ready = true;</script>"


class PhenomSourceTests(unittest.TestCase):
    def test_public_results_are_normalized_with_direct_job_url(self):
        html = page([{
            "jobSeqNo": "EXAMPLE42",
            "jobId": "R42",
            "title": "Store Associate",
            "country": "United States",
            "cityState": "Orem, Utah",
            "type": "Part Time",
            "category": "Retail",
            "descriptionTeaser": "Help customers and support store operations.",
            "postedDate": "2026-11-01T00:00:00Z",
        }])
        with patch("job_sources.phenom._fetch_html", return_value=html):
            source, records = phenom.fetch_jobs({
                "employer": "Example",
                "base_url": "https://jobs.example.com",
                "reference_number": "EXAMPLE",
                "search_queries": ["store associate"],
                "max_jobs": 25,
            })
        self.assertEqual(source, "Phenom:EXAMPLE")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["external_job_id"], "R42")
        self.assertEqual(records[0]["location"], "Orem, Utah")
        self.assertEqual(records[0]["employment_type"], "Part Time")
        self.assertEqual(
            records[0]["source_url"],
            "https://jobs.example.com/us/en/job/EXAMPLE42/store-associate",
        )

    def test_configured_source_id_supports_provider_migrations(self):
        html = page([{
            "jobId": "R42",
            "jobSeqNo": "EXAMPLE42",
            "title": "Store Associate",
            "country": "United States",
        }])
        with patch("job_sources.phenom._fetch_html", return_value=html):
            source, _ = phenom.fetch_jobs({
                "employer": "Example",
                "base_url": "https://jobs.example.com",
                "reference_number": "EXAMPLE",
                "source_id": "Workday:example:Careers",
            })
        self.assertEqual(source, "Workday:example:Careers")

    def test_non_us_and_duplicate_results_are_excluded(self):
        jobs = [
            {"jobSeqNo": "1", "title": "Associate", "country": "Canada"},
            {"jobSeqNo": "2", "title": "Associate", "country": "United States"},
            {"jobSeqNo": "2", "title": "Associate", "country": "United States"},
        ]
        with patch("job_sources.phenom._fetch_html", return_value=page(jobs)):
            _, records = phenom.fetch_jobs({
                "employer": "Example",
                "base_url": "https://jobs.example.com",
                "reference_number": "EXAMPLE",
            })
        self.assertEqual([record["external_job_id"] for record in records], ["2"])

    def test_rejects_unsafe_base_url(self):
        with self.assertRaisesRegex(ValueError, "invalid Phenom"):
            phenom.fetch_jobs({
                "employer": "Example",
                "base_url": "http://jobs.example.com",
                "reference_number": "EXAMPLE",
            })

    def test_missing_embedded_data_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "search data"):
            phenom._jobs_from_html("<html></html>")


if __name__ == "__main__":
    unittest.main()
