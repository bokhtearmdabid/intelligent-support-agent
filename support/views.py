
from django.conf import settings

from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework.viewsets import ReadOnlyModelViewSet

from django.db.models import Prefetch

from .graph import run_agent
from .llm import LLMUnavailable
from .models import SupportConversation
from .serializers import (
    ChatRequestSerializer,
    ConversationDetailSerializer,
    ConversationListSerializer,
    RefundRequest,
)
from .services import (
    conversations_for_customer,
    get_conversation_for_customer,
    recent_history,
    save_exchange,
)
from .refunds import link_request_to_conversation
from .budget import over_budget
import logging
import time

logger = logging.getLogger(__name__)


def _log_turn(user, outcome, started, result=None):
    """বার্তার বিষয়বস্তু লগ হয় না: শুধু সংখ্যা ও tool-নাম।"""
    latency_ms = int((time.monotonic() - started) * 1000)
    logger.info(
        "chat_turn user=%s outcome=%s latency_ms=%s intent=%s rag=%s tools=%s in=%s out=%s model=%s prompt=%s",
        user.pk, outcome, latency_ms,
        getattr(result, "intent", ""), getattr(result, "retrieval_status", ""),
        ",".join(t["tool"] for t in getattr(result, "tool_trace", ())),
        getattr(result, "input_tokens", None), getattr(result, "output_tokens", None),
        getattr(result, "model_name", ""), getattr(result, "prompt_version", ""),
    )
    return latency_ms


class ChatView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "chat"

    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = serializer.validated_data["message"]
        conversation_id = serializer.validated_data.get("conversation_id")

        conversation = None
        history = []
        if conversation_id:
            try:
                conversation = get_conversation_for_customer(
                    request.user, conversation_id
                )
            except SupportConversation.DoesNotExist:
                raise NotFound()   # অন্যেরটা আর অস্তিত্বহীন: একই উত্তর
            history = recent_history(conversation, settings.CHAT_HISTORY_LIMIT)

        # মালিকানা যাচাই শেষ। খরচ-সীমা: টাকা খরচের আগে
        if over_budget(request.user):
            return Response(
                {"detail": "Daily usage limit reached. Please try again tomorrow "
                           "or contact the support team."},
                status=429,
            )

        started = time.monotonic()
        try:
            result = run_agent(request.user, history, message)
        except LLMUnavailable:
            _log_turn(request.user, "unavailable", started)
            return Response(
                {"detail": "The assistant is temporarily unavailable. "
                           "Please try again in a moment."},
                status=503,
            )

        latency_ms = _log_turn(request.user, "ok", started, result)
        conversation = save_exchange(
            request.user, conversation, message, result,
            sources=result.sources,
            retrieval_status=result.retrieval_status,
            tool_trace=result.tool_trace,
            intent=result.intent,
            latency_ms=latency_ms,
        )
        payload = {
            "conversation_id": conversation.public_id,
            "reply": result.text,
            "sources": list(result.sources),
        }
        if result.pending_request:
            link_request_to_conversation(result.pending_request, request.user, conversation)
            payload["pending_request"] = result.pending_request
        return Response(payload, status=201)

class ConversationViewSet(ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    lookup_field = "public_id"

    def get_queryset(self):
        qs = conversations_for_customer(self.request.user)
        if self.action == "retrieve":
            qs = qs.prefetch_related(
                "messages",
                Prefetch("refund_requests",
                         queryset=RefundRequest.objects.select_related("order")),
            )
        return qs

    def get_serializer_class(self):
        if self.action == "retrieve":
            return ConversationDetailSerializer

        return ConversationListSerializer
    
