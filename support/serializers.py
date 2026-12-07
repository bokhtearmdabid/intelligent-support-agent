from django.conf import settings
from rest_framework import serializers
from .models import ChatMessage, RefundRequest, SupportConversation


class ChatRequestSerializer(serializers.Serializer):
    conversation_id = serializers.UUIDField(required=False)
    message = serializers.CharField(
        max_length=settings.CHAT_MESSAGE_MAX_CHARS, trim_whitespace=True
    )


class MessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatMessage
        fields = ("role", "content", "created_at", "sources")
        read_only_fields = fields


class ConversationListSerializer(serializers.ModelSerializer):
    conversation_id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = SupportConversation
        fields = ("conversation_id", "title", "status", "updated_at")
        read_only_fields = fields


class RefundRequestBriefSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    order_number = serializers.CharField(source="order.order_number", read_only=True)

    class Meta:
        model = RefundRequest
        fields = ("id", "order_number", "status", "created_at", "decided_at")
        read_only_fields = fields


class ConversationDetailSerializer(ConversationListSerializer):
    messages = MessageSerializer(many=True, read_only=True)
    refund_requests = RefundRequestBriefSerializer(many=True, read_only=True)

    class Meta(ConversationListSerializer.Meta):
        fields = ConversationListSerializer.Meta.fields + ("messages", "refund_requests")
        read_only_fields = fields