import uuid

from django.conf import settings
from django.db import models


class SupportConversation(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="conversations",
    )
    title = models.CharField(max_length=100, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.OPEN
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["customer", "-updated_at"])]

    def __str__(self):
        return f"{self.customer} - {self.title or self.public_id}"


class ChatMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    conversation = models.ForeignKey(
        SupportConversation, on_delete=models.CASCADE, related_name="messages"
    )
    role = models.CharField(max_length=10, choices=Role.choices)
    content = models.TextField()

    # শুধু assistant মেসেজে; customer-কে দেখানো হয় না
    model_name = models.CharField(max_length=100, blank=True)
    prompt_version = models.CharField(max_length=20, blank=True)
    sources = models.JSONField(default=list, blank=True)
    retrieval_status = models.CharField(max_length=12, blank=True)
    tool_calls = models.JSONField(default=list, blank=True)
    input_tokens = models.PositiveIntegerField(null=True, blank=True)
    output_tokens = models.PositiveIntegerField(null=True, blank=True)
    intent = models.CharField(max_length=12, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["conversation", "created_at"])]

class RefundRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class Notify(models.TextChoices):
        WAITING = "waiting", "Waiting"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    order = models.ForeignKey(
        "shop.Order", on_delete=models.PROTECT, related_name="refund_requests"
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="refund_requests"
    )
    conversation = models.ForeignKey(
        SupportConversation, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="refund_requests",
    )
    reason = models.CharField(max_length=500)
    amount = models.DecimalField(max_digits=12, decimal_places=2)    # অনুরোধের মুহূর্তের snapshot
    eligibility = models.JSONField(default=dict, blank=True)         # তখনকার যোগ্যতা-হিসাব
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    graph_thread_id = models.CharField(max_length=64, blank=True)    # কোন থামানো run resume হবে

    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.PROTECT, related_name="decided_refund_requests",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)     # customer-কে দেখানো হয়
    notify_status = models.CharField(max_length=10, choices=Notify.choices, default=Notify.WAITING)
    notify_claimed_at = models.DateTimeField(null=True, blank=True)  
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["order"], condition=models.Q(status="pending"),
                name="one_pending_refund_per_order",
            ),
            models.UniqueConstraint(
                fields=["order"], condition=models.Q(status="approved"),
                name="one_approved_refund_per_order",
            ),
            models.UniqueConstraint(
                fields=["graph_thread_id"], condition=~models.Q(graph_thread_id=""),
                name="unique_graph_thread_per_refund",
            ),
        ]

    def __str__(self):
        return f"{self.order_id}:{self.status}"        