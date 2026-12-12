from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from tenants.models import TenantRole
from tenants.services import has_tenant_role, scope_queryset_to_user_tenants

from .models import AttendanceEvent
from .serializers import AttendanceEventSerializer


class AttendanceEventViewSet(viewsets.ModelViewSet):
    queryset = AttendanceEvent.objects.none()
    serializer_class = AttendanceEventSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = AttendanceEvent.objects.all().order_by("-id")
        return scope_queryset_to_user_tenants(
            queryset, self.request.user, tenant_field="tenant_id"
        )

    def _require_write_role(self, tenant):
        if not has_tenant_role(self.request.user, tenant, TenantRole.OPERATOR):
            raise PermissionDenied("Insufficient role to modify attendance events.")

    def perform_create(self, serializer):
        self._require_write_role(serializer.validated_data["tenant"])
        serializer.save()

    def perform_update(self, serializer):
        self._require_write_role(serializer.instance.tenant)
        self._require_write_role(
            serializer.validated_data.get("tenant", serializer.instance.tenant)
        )
        serializer.save()

    def perform_destroy(self, instance):
        self._require_write_role(instance.tenant)
        instance.delete()
