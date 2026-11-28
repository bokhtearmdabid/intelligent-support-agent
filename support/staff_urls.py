from rest_framework.routers import SimpleRouter

from .staff_views import RefundRequestViewSet

router = SimpleRouter()
router.register("refund-requests", RefundRequestViewSet, basename="refund-request")
urlpatterns = router.urls