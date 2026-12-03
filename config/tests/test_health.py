from unittest.mock import MagicMock, patch

from django.test import TestCase


class HealthTests(TestCase):
    def test_liveness_needs_no_login_and_never_touches_the_database(self):
        with patch("config.health.connection") as conn:
            response = self.client.get("/healthz/")
        self.assertEqual((response.status_code, response.json()), (200, {"status": "ok"}))
        conn.cursor.assert_not_called()

    def test_readiness_is_ok_when_database_and_cache_work(self):
        response = self.client.get("/readyz/")
        self.assertEqual((response.status_code, response.json()), (200, {"status": "ok"}))

    def test_readiness_failure_is_503_and_leaks_nothing(self):
        conn = MagicMock()
        conn.cursor.side_effect = RuntimeError("password=hunter2 host=internal-db")
        with patch("config.health.connection", conn):
            response = self.client.get("/readyz/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
        self.assertNotIn("hunter2", response.content.decode())

    def test_responses_are_never_cached(self):
        for path in ("/healthz/", "/readyz/"):
            self.assertIn("no-store", self.client.get(path)["Cache-Control"])

    def test_only_safe_methods_are_allowed(self):
        for path in ("/healthz/", "/readyz/"):
            self.assertEqual(self.client.post(path).status_code, 405)