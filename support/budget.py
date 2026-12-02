from datetime import timedelta

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from .models import ChatMessage


def tokens_used_last_24h(user):
    since = timezone.now() - timedelta(hours=24)
    totals = ChatMessage.objects.filter(
        conversation__customer=user, role=ChatMessage.Role.ASSISTANT, created_at__gte=since
    ).aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"))
    return (totals["i"] or 0) + (totals["o"] or 0)


def over_budget(user):
    budget = settings.DAILY_TOKEN_BUDGET
    return budget > 0 and tokens_used_last_24h(user) >= budget