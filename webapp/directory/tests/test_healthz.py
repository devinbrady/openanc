from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse


class HealthzTests(TestCase):
    """Fly's health check hits /healthz on every machine every 15 seconds. It must never touch
    the database, or a scale-to-zero Postgres (Neon's free tier) would never get to suspend."""

    def test_returns_ok(self):
        response = self.client.get(reverse('directory:healthz'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'ok')

    def test_makes_no_database_queries(self):
        with CaptureQueriesContext(connection) as queries:
            self.client.get(reverse('directory:healthz'))
        self.assertEqual(len(queries), 0)

    def test_is_not_cached(self):
        response = self.client.get(reverse('directory:healthz'))
        self.assertIn('no-cache', response.headers.get('Cache-Control', ''))
