from django.contrib import admin

from .models import ChatMessage, SupportConversation

from .models import RefundRequest


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    can_delete = False
    readonly_fields = ("role", "content", "model_name", "prompt_version",
                       "input_tokens", "output_tokens", "created_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(SupportConversation)
class SupportConversationAdmin(admin.ModelAdmin):
    list_display = ("public_id", "customer", "title", "status", "updated_at")
    readonly_fields = ("public_id", "created_at", "updated_at")
    inlines = [ChatMessageInline]

@admin.register(RefundRequest)
class RefundRequestAdmin(admin.ModelAdmin):
    list_display = ("public_id", "order", "customer", "amount", "status",
                    "decided_by", "notify_status", "created_at")
    list_filter = ("status", "notify_status")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False    