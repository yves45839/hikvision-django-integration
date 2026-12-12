from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from devices.models import Device
from events.models import AttendanceEvent
from tenants.models import Tenant, TenantMembership, TenantRole


User = get_user_model()


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AttendanceEventIsolationTests(APITestCase):
    URL = "/api/events/"

    @classmethod
    def setUpTestData(cls):
        cls.user_a = User.objects.create_user(username="alice", password="test-only")
        cls.user_b = User.objects.create_user(username="bob", password="test-only")
        cls.viewer = User.objects.create_user(username="viewer", password="test-only")
        cls.outsider = User.objects.create_user(username="outsider", password="test-only")
        cls.tenant_a = Tenant.objects.create(name="Tenant A", code="tenant-a")
        cls.tenant_b = Tenant.objects.create(name="Tenant B", code="tenant-b")
        for user, tenant, role in (
            (cls.user_a, cls.tenant_a, TenantRole.OPERATOR),
            (cls.user_b, cls.tenant_b, TenantRole.OPERATOR),
            (cls.viewer, cls.tenant_a, TenantRole.VIEWER),
        ):
            TenantMembership.objects.create(user=user, tenant=tenant, role=role)
        cls.device_a = Device.objects.create(
            owner=cls.user_a, tenant=cls.tenant_a, dev_index="dev-a", serial_number="SN-A"
        )
        cls.device_b = Device.objects.create(
            owner=cls.user_b, tenant=cls.tenant_b, dev_index="dev-b", serial_number="SN-B"
        )
        cls.event_a = AttendanceEvent.objects.create(
            tenant=cls.tenant_a, device=cls.device_a, user_id="E1001",
            timestamp="2026-02-01T08:00:00Z", event_type="checkin",
        )
        cls.event_b = AttendanceEvent.objects.create(
            tenant=cls.tenant_b, device=cls.device_b, user_id="E2001",
            timestamp="2026-02-01T08:05:00Z", event_type="checkin",
        )

    def payload(self, tenant, device):
        return {
            "tenant": tenant.pk, "device": device.pk, "user_id": "E3001",
            "timestamp": "2026-02-01T09:00:00Z", "event_type": "checkin",
        }

    def detail(self, event):
        return f"{self.URL}{event.pk}/"

    def test_user_only_sees_events_for_member_tenants(self):
        self.client.force_authenticate(self.user_a)
        response = self.client.get(self.URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.data["results"] if isinstance(response.data, dict) else response.data
        self.assertEqual({row["id"] for row in rows}, {self.event_a.pk})

    def test_outsider_sees_no_events(self):
        self.client.force_authenticate(self.outsider)
        response = self.client.get(self.URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.data["results"] if isinstance(response.data, dict) else response.data
        self.assertEqual(len(rows), 0)

    def test_operator_creates_in_own_tenant(self):
        self.client.force_authenticate(self.user_a)
        response = self.client.post(self.URL, self.payload(self.tenant_a, self.device_a), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(AttendanceEvent.objects.filter(pk=response.data["id"], tenant=self.tenant_a).exists())

    def test_cross_tenant_create_denied(self):
        self.client.force_authenticate(self.user_a)
        response = self.client.post(self.URL, self.payload(self.tenant_b, self.device_b), format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(AttendanceEvent.objects.count(), 2)

    def test_outsider_cannot_create(self):
        self.client.force_authenticate(self.outsider)
        response = self.client.post(self.URL, self.payload(self.tenant_a, self.device_a), format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_cross_tenant_device_denied_on_create_and_update(self):
        self.client.force_authenticate(self.user_a)
        response = self.client.post(self.URL, self.payload(self.tenant_a, self.device_b), format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.client.patch(self.detail(self.event_a), {"device": self.device_b.pk}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.event_a.refresh_from_db()
        self.assertEqual(self.event_a.device_id, self.device_a.pk)

    def test_other_tenant_event_cannot_be_modified_or_deleted(self):
        self.client.force_authenticate(self.user_a)
        self.assertEqual(self.client.patch(self.detail(self.event_b), {"user_id": "changed"}, format="json").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.delete(self.detail(self.event_b)).status_code, status.HTTP_404_NOT_FOUND)
        self.event_b.refresh_from_db()
        self.assertEqual(self.event_b.user_id, "E2001")

    def test_viewer_can_read_but_not_write(self):
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get(self.detail(self.event_a)).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.post(self.URL, self.payload(self.tenant_a, self.device_a), format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(self.detail(self.event_a), {"user_id": "changed"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(self.detail(self.event_a)).status_code, status.HTTP_403_FORBIDDEN)

    def test_event_cannot_move_between_authorized_tenants(self):
        TenantMembership.objects.create(user=self.user_a, tenant=self.tenant_b, role=TenantRole.OPERATOR)
        self.client.force_authenticate(self.user_a)
        response = self.client.patch(
            self.detail(self.event_a),
            {"tenant": self.tenant_b.pk, "device": self.device_b.pk},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.event_a.refresh_from_db()
        self.assertEqual(self.event_a.tenant_id, self.tenant_a.pk)

    def test_operator_can_update_and_delete_own_event(self):
        self.client.force_authenticate(self.user_a)
        response = self.client.patch(self.detail(self.event_a), {"event_type": "checkout"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.event_a.refresh_from_db()
        self.assertEqual(self.event_a.event_type, "checkout")
        self.assertEqual(self.client.delete(self.detail(self.event_a)).status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(AttendanceEvent.objects.filter(pk=self.event_a.pk).exists())
