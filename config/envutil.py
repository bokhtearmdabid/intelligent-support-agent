import os

from django.core.exceptions import ImproperlyConfigured

TRUTHY = {"1", "true", "yes", "on"}
WEAK_KEY_MARKERS = ("change-me", "changeme", "django-insecure")


def env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in TRUTHY


def env_list(name, default=""):
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def validate_secret_key(key, debug):
    """DEBUG বন্ধ থাকলে দুর্বল বা placeholder কী নিয়ে চালু হতেই দেয় না।"""
    if not key:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY is not set")
    if debug:
        return key
    lowered = key.lower()
    if len(key) < 32 or any(marker in lowered for marker in WEAK_KEY_MARKERS):
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY looks weak or like a placeholder. "
            "Use a long random value (32+ characters) when DEBUG is off."
        )
    return key