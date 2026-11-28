"""Read-only integration tests for daily ping analytics (Issue #45)."""

import json
import subprocess
import unittest
from datetime import date
from urllib.request import urlopen


ROOT = "http://127.0.0.1:8000"
ENDPOINT = ROOT + "/api/v1/analytics/daily-ping-counts"


class AnalyticsIntegrationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        """Retrieve API results and independent database results."""

        with urlopen(ENDPOINT, timeout=30) as response:
            cls.status_code = response.status
            cls.data = json.loads(response.read())

        cls.items = cls.data["items"]

        query = """
            SELECT
                DATE_TRUNC('day', ts)::date AS date,
                COUNT(ping_id) AS count
            FROM public.location_ping
            GROUP BY DATE_TRUNC('day', ts)
            ORDER BY date ASC;
        """

        result = subprocess.run(
            [
                "docker", "compose", "exec", "-T", "postgres",
                "psql", "-X", "-v", "ON_ERROR_STOP=1",
                "-U", "naturaljoiners",
                "-d", "cartracking",
                "-A", "-t", "-F", ",",
                "-c", query,
            ],
            capture_output=True,
            text=True,
            check=True,
        )

        cls.expected = []

        for line in result.stdout.splitlines():
            if line.strip():
                day, count = line.strip().split(",")

                cls.expected.append({
                    "date": day,
                    "count": int(count),
                })

    def test_01_http_status(self):
        """The endpoint returns HTTP 200."""

        self.assertEqual(self.status_code, 200)

    def test_02_response_structure(self):
        """The response contains items and count."""

        self.assertIsInstance(self.data, dict)
        self.assertIn("items", self.data)
        self.assertIn("count", self.data)
        self.assertIsInstance(self.items, list)
        self.assertIsInstance(self.data["count"], int)

    def test_03_collection_count(self):
        """The collection count matches the number of daily records."""

        self.assertEqual(self.data["count"], len(self.items))

    def test_04_daily_record_structure(self):
        """Each record contains a valid date and positive ping count."""

        for item in self.items:
            self.assertIn("date", item)
            self.assertIn("count", item)

            self.assertIsInstance(item["date"], str)
            self.assertEqual(
                date.fromisoformat(item["date"]).isoformat(),
                item["date"],
            )

            self.assertIsInstance(item["count"], int)
            self.assertGreater(item["count"], 0)

    def test_05_chronological_order(self):
        """Daily records are returned chronologically."""

        dates = [item["date"] for item in self.items]

        self.assertEqual(dates, sorted(dates))

    def test_06_unique_dates(self):
        """Each calendar date appears only once."""

        dates = [item["date"] for item in self.items]

        self.assertEqual(len(dates), len(set(dates)))

    def test_07_database_day_count(self):
        """The number of daily records matches PostgreSQL."""

        self.assertEqual(len(self.items), len(self.expected))

    def test_08_total_ping_count(self):
        """The aggregated ping total matches PostgreSQL."""

        api_total = sum(item["count"] for item in self.items)

        database_total = sum(
            item["count"] for item in self.expected
        )

        self.assertEqual(api_total, database_total)

    def test_09_exact_database_results(self):
        """Every daily count and its order match independent SQL."""

        self.assertEqual(self.items, self.expected)

    def test_10_openapi_documentation(self):
        """The analytics endpoint is documented in OpenAPI."""

        with urlopen(
            ROOT + "/openapi.json",
            timeout=30,
        ) as response:
            schema = json.loads(response.read())

        path = "/api/v1/analytics/daily-ping-counts"

        self.assertIn(path, schema["paths"])
        self.assertIn("get", schema["paths"][path])

        operation = schema["paths"][path]["get"]

        self.assertIn("Analytics", operation["tags"])
        self.assertIn("200", operation["responses"])
        self.assertIn("500", operation["responses"])


if __name__ == "__main__":
    unittest.main(verbosity=2)