from rest_framework import serializers

from .models import AttendanceEvent


class AttendanceEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttendanceEvent
        fields = [
            "id", "tenant", "device", "user_id", "timestamp", "event_type", "created_at"
        ]

    def validate(self, attrs):
        tenant = attrs.get("tenant", getattr(self.instance, "tenant", None))
        device = attrs.get("device", getattr(self.instance, "device", None))

        # Even a user with access to several tenants must not associate an
        # event with a device belonging to another tenant or move old events.
        if self.instance is not None and tenant.pk != self.instance.tenant_id:
            raise serializers.ValidationError(
                {"tenant": "An existing event cannot change tenant."}
            )
        if device is None or tenant is None or device.tenant_id != tenant.pk:
            raise serializers.ValidationError(
                {"device": "The device must belong to the event's tenant."}
            )
        return attrs
