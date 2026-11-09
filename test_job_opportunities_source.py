"""Security, quota, geography, and normalization tests for JOA."""

import os
import unittest
from unittest.mock import patch

from job_sources import job_opportunities


class JobOpportunitiesSourceTests(unittest.TestCase):
    def sample_job(self):
        return {"id": "joa-123", "title": "Retail Team Member", "company": "Example Store",
                "city": "Orem", "region": "UT", "country": "US", "remote": "on_site",
                "employment_type": "Part-time", "description": "Help customers. Must be able to work weekends.",
                "apply_url": "https://apply.example.com/jobs/123", "canonical_url": "https://example.com/jobs/123",
                "posted_at": "2026-11-08T12:00:00Z",
                "last_verified_at": "2026-11-09T12:00:00Z", "salary_min": 15, "salary_max": 18,
                "salary_currency": "USD", "salary_period": "hour"}

    def test_key_stays_in_header_and_queries_are_on_site_us(self):
        responses = [{"records_limit_month": 1000, "records_used_month": 200},
                     {"data": [self.sample_job()], "next_cursor": None, "has_more": False}]
        with patch.dict(os.environ, {"JOB_OPPORTUNITIES_API_KEY": "secret"}), patch(
            "job_sources.job_opportunities.fetch_json", side_effect=responses
        ) as fetch:
            source, jobs = job_opportunities.fetch_jobs({"max_records_per_sync": 1, "monthly_reserve": 100,
                                                         "state_batches": [{"states": "UT", "records": 1}]})
        self.assertEqual(source, "Job Opportunities API")
        self.assertEqual(jobs[0]["location"], "Orem, UT")
        self.assertEqual(jobs[0]["pay"], "USD 15–18/hour")
        self.assertFalse(jobs[0]["is_remote"])
        self.assertEqual(jobs[0]["application_url"], "https://apply.example.com/jobs/123")
        self.assertEqual(jobs[0]["source_url"], "https://example.com/jobs/123")
        request_url = fetch.call_args_list[1].args[0]
        self.assertNotIn("secret", request_url)
        self.assertIn("country=US", request_url)
        self.assertIn("state=UT", request_url)
        self.assertNotIn("remote=", request_url)
        self.assertNotIn("max_per_company", request_url)
        self.assertEqual(fetch.call_args_list[1].kwargs["headers"]["Authorization"], "Bearer secret")

    def test_monthly_reserve_stops_requests_before_quota_is_spent(self):
        with patch.dict(os.environ, {"JOB_OPPORTUNITIES_API_KEY": "secret"}), patch(
            "job_sources.job_opportunities.fetch_json",
            return_value={"records_limit_month": 1000, "records_used_month": 900},
        ) as fetch:
            with self.assertRaisesRegex(RuntimeError, "safety reserve"):
                job_opportunities.fetch_jobs({"monthly_reserve": 100})
        self.assertEqual(fetch.call_count, 1)

    def test_single_salary_amount_is_normalized_as_a_valid_range(self):
        job = self.sample_job()
        job.pop("salary_max")
        responses = [{"records_limit_month": 1000, "records_used_month": 0},
                     {"data": [job], "next_cursor": None, "has_more": False}]
        with patch.dict(os.environ, {"JOB_OPPORTUNITIES_API_KEY": "secret"}), patch(
            "job_sources.job_opportunities.fetch_json", side_effect=responses
        ):
            _source, jobs = job_opportunities.fetch_jobs({
                "max_records_per_sync": 1,
                "state_batches": [{"states": "UT", "records": 1}],
            })
        self.assertEqual(jobs[0]["salary_min"], 15)
        self.assertEqual(jobs[0]["salary_max"], 15)


if __name__ == "__main__":
    unittest.main()
