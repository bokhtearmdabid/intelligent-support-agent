from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import Customer


def with_proxies(count):
    return override_settings(REST_FRAMEWORK={**settings.REST_FRAMEWORK, "NUM_PROXIES": count})


class LoginThrottleProxyTests(APITestCase):
    def setUp(self):
        cache.clear()
        Customer.objects.create_user("a@test.com", "Pass!12345")

    def attempt(self, forwarded_for=None):
        extra = {"HTTP_X_FORWARDED_FOR": forwarded_for} if forwarded_for else {}
        return self.client.post(
            "/api/auth/login/", {"email": "a@test.com", "password": "wrong"},
            format="json", **extra,
        )

    def test_spoofed_forwarded_for_cannot_bypass_the_login_limit(self):
        with with_proxies(0):
            codes = [self.attempt(f"10.0.0.{i}").status_code for i in range(7)]
        self.assertEqual(codes[:5], [400] * 5)
        self.assertEqual(codes[5:], [429, 429])        # প্রতিবার আলাদা IP বসালেও থামে

    def test_behind_one_proxy_only_the_proxy_appended_address_counts(self):
        with with_proxies(1):
            for i in range(5):
                # client নিজের বানানো প্রথম অংশ বদলাচ্ছে, proxy-র যোগ করা শেষ অংশ এক
                self.assertEqual(self.attempt(f"1.1.1.{i}, 9.9.9.9").status_code, 400)
            self.assertEqual(self.attempt("2.2.2.2, 9.9.9.9").status_code, 429)
            self.assertEqual(self.attempt("2.2.2.2, 8.8.8.8").status_code, 400)   # অন্য আসল client

    def test_the_setting_is_never_left_unset(self):
        self.assertIn("NUM_PROXIES", settings.REST_FRAMEWORK)
        self.assertIsNotNone(settings.REST_FRAMEWORK["NUM_PROXIES"])