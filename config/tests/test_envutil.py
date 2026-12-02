import os
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from config.envutil import env_bool, env_list, validate_secret_key

GOOD_KEY = "k" * 50


class EnvTests(SimpleTestCase):
    def test_env_bool(self):
        for value in ("1", "true", "True", " YES ", "on"):
            with patch.dict(os.environ, {"X": value}):
                self.assertTrue(env_bool("X"), value)
        for value in ("0", "false", "no", "", "off", "maybe"):
            with patch.dict(os.environ, {"X": value}):
                self.assertFalse(env_bool("X"), value)
        self.assertTrue(env_bool("SURELY_UNSET_VAR", True))
        self.assertFalse(env_bool("SURELY_UNSET_VAR"))

    def test_env_list(self):
        with patch.dict(os.environ, {"X": "a, b ,,c"}):
            self.assertEqual(env_list("X"), ["a", "b", "c"])
        self.assertEqual(env_list("SURELY_UNSET_VAR", "x,y"), ["x", "y"])
        self.assertEqual(env_list("SURELY_UNSET_VAR"), [])


class SecretKeyTests(SimpleTestCase):
    def test_missing_key_always_fails(self):
        for debug in (True, False):
            with self.assertRaises(ImproperlyConfigured):
                validate_secret_key("", debug)

    def test_weak_or_placeholder_keys_fail_when_debug_is_off(self):
        for key in ("short", "change-me-" + "x" * 40, "django-insecure-" + "x" * 40, "k" * 31):
            with self.assertRaises(ImproperlyConfigured, msg=key):
                validate_secret_key(key, False)

    def test_good_key_and_debug_mode_pass(self):
        self.assertEqual(validate_secret_key(GOOD_KEY, False), GOOD_KEY)
        self.assertEqual(validate_secret_key("short", True), "short")