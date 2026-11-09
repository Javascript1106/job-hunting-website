"""Security and normalization tests for the Himalayas adapter."""

import os
import unittest
from unittest.mock import patch

from job_sources import himalayas


class HimalayasSourceTests(unittest.TestCase):
    def test_api_key_stays_in_authorization_header(self):
        payload = {
            "jobs": [{
                "guid": "remote-123",
                "title": "Customer Support Associate",
                "companyName": "Example Company",
                "description": "<p>Help customers by email and chat.</p>",
                "employmentType": "Full Time",
                "seniority": ["Entry-level"],
                "minSalary": 18,
                "maxSalary": 22,
                "salaryPeriod": "hourly",
                "locationRestrictions": [
                    {"alpha2": "US", "name": "United States"}
                ],
                "categories": ["Customer Service"],
                "parentCategories": [],
                "pubDate": 1794182400,
                "expiryDate": 1796774400,
                "applicationLink": "https://himalayas.app/jobs/example-company/support",
            }]
        }
        with patch.dict(os.environ, {"HIMALAYAS_API_KEY": "secret-key"}), patch(
            "job_sources.himalayas.fetch_json", return_value=payload
        ) as fetch:
            source, jobs = himalayas.fetch_jobs({
                "country": "US", "pages": 1, "max_jobs": 20
            })

        self.assertEqual(source, "Himalayas")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["location"], "Remote — United States")
        self.assertEqual(jobs[0]["salary_period"], "hour")
        self.assertTrue(jobs[0]["is_remote"])
        self.assertIn("must be 18", jobs[0]["requirements"])
        self.assertIn("Remote-only listing", jobs[0]["experience"])
        url = fetch.call_args.args[0]
        headers = fetch.call_args.kwargs["headers"]
        self.assertNotIn("secret-key", url)
        self.assertEqual(headers["Authorization"], "Bearer secret-key")

    def test_key_is_optional_and_worldwide_roles_are_labeled(self):
        payload = {"jobs": [{
            "guid": "worldwide-1",
            "title": "Support Specialist",
            "companyName": "Global Company",
            "excerpt": "Support customers remotely.",
            "locationRestrictions": [],
            "applicationLink": "https://himalayas.app/jobs/global/support",
        }]}
        with patch.dict(os.environ, {}, clear=True), patch(
            "job_sources.himalayas.fetch_json", return_value=payload
        ) as fetch:
            _source, jobs = himalayas.fetch_jobs({
                "country": "US", "pages": 1, "max_jobs": 20
            })
        self.assertEqual(jobs[0]["location"], "Remote — Worldwide")
        self.assertIsNone(fetch.call_args.kwargs["headers"])

    def test_duplicate_ids_across_pages_are_removed(self):
        job = {
            "guid": "same-id",
            "title": "Remote Assistant",
            "companyName": "Example",
            "excerpt": "Assist the team.",
            "locationRestrictions": [{"alpha2": "US"}],
            "applicationLink": "https://himalayas.app/jobs/example/assistant",
        }
        with patch("job_sources.himalayas.fetch_json", side_effect=[
            {"jobs": [job]}, {"jobs": [job]},
        ]):
            _source, jobs = himalayas.fetch_jobs({
                "country": "US", "pages": 2, "max_jobs": 20
            })
        self.assertEqual(len(jobs), 1)


if __name__ == "__main__":
    unittest.main()
