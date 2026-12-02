import logging

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)


@never_cache
@require_safe
def healthz(request):
    """Liveness: প্রক্রিয়াটা সাড়া দিচ্ছে? (DB ছোঁয় না)"""
    return JsonResponse({"status": "ok"})


@never_cache
@require_safe
def readyz(request):
    """Readiness: ট্র্যাফিক নেওয়ার মতো অবস্থা? DB ও cache কাজ করছে?"""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        cache.set("readyz", "1", 5)
        if cache.get("readyz") != "1":
            raise RuntimeError("cache round-trip failed")
    except Exception:
        logger.exception("readiness check failed")          # বিস্তারিত শুধু লগে
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})