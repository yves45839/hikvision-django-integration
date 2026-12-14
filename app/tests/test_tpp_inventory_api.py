from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase
from devices.models import Device
from tenants.models import Tenant, TenantMembership, TenantRole


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class TPPInventoryApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Tenant.objects.create(code="tpp-a", name="A")
        cls.b = Tenant.objects.create(code="tpp-b", name="B")
        cls.empty = Tenant.objects.create(code="tpp-empty", name="Empty")
        cls.user = get_user_model().objects.create_user(username="tpp-owner", password="synthetic")
        TenantMembership.objects.create(user=cls.user, tenant=cls.a, role=TenantRole.TENANT_ADMIN)
        TenantMembership.objects.create(user=cls.user, tenant=cls.empty, role=TenantRole.TENANT_ADMIN)
        Device.objects.create(tenant=cls.a, serial_number="EHOME-A", dev_index="IDX-A", status="pending")
        Device.objects.create(tenant=cls.b, serial_number="EHOME-B", dev_index="IDX-B", status="pending")

    def setUp(self):
        self.client.force_authenticate(self.user)

    @patch("hik_gateway.views.get_shared_gateway_client")
    def test_empty_tenant_does_not_inherit_shared_inventory(self, gateway):
        response = self.client.get("/api/hikgateway/devices/?tenant=tpp-empty")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])
        gateway.assert_not_called()

    @patch("hik_gateway.views.get_shared_gateway_client")
    def test_only_exact_registered_identity_is_visible(self, gateway):
        gateway.return_value.device_list_all.return_value = {"SearchResult": {"MatchList": [
            {"Device": {"devIndex":"IDX-A", "EhomeParams":{"EhomeID":"EHOME-A", "EhomeKey":"synthetic-sensitive"}, "serialNumber":"PHYSICAL-A", "devStatus":"online"}},
            {"Device": {"devIndex":"IDX-B", "EhomeParams":{"EhomeID":"EHOME-B"}, "devStatus":"offline"}},
            {"Device": {"devIndex":"IDX-UNASSIGNED", "EhomeParams":{"EhomeID":"EHOME-UNASSIGNED"}, "devStatus":"online"}},
        ]}}
        result = self.client.get("/api/hikgateway/devices/?tenant=tpp-a")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["count"], 1)
        row = result.data["results"][0]
        self.assertEqual(row["serial_number"], "EHOME-A")
        self.assertEqual(row["status"], "online")
        self.assertTrue(row["connection_verified"])
        self.assertNotIn("raw", row)
        self.assertNotIn("synthetic-sensitive", str(result.data))

    @patch("hik_gateway.views.get_shared_gateway_client")
    def test_registered_device_remains_visible_during_gateway_outage(self, gateway):
        gateway.side_effect = RuntimeError("synthetic outage")
        response = self.client.get("/api/hikgateway/devices/?tenant=tpp-a")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["status"], "pending")
        self.assertFalse(response.data["results"][0]["connection_verified"])
        self.assertEqual(response.data["gateway_state"], "unavailable")

    @patch("hik_gateway.views.get_shared_gateway_client")
    def test_foreign_reads_and_raw_inventory_are_denied(self, gateway):
        self.assertEqual(self.client.get("/api/hikgateway/devices/?tenant=tpp-a&normalized=0").status_code, 403)
        self.assertEqual(self.client.get("/api/hikgateway/devices/?unassigned_only=1").status_code, 403)
        self.assertEqual(self.client.get("/api/hik/devices?tenant=tpp-a&format=json").status_code, 403)
        self.assertEqual(self.client.get("/api/hikdevice/devices?tenant=tpp-a").status_code, 403)
        self.assertEqual(self.client.post("/api/hikgateway/acs-events/", {"dev_index":"IDX-B"}, format="json").status_code, 404)
        self.assertEqual(self.client.post("/api/hikgateway/read-card/", {"dev_index":"IDX-B"}, format="json").status_code, 404)
        gateway.assert_not_called()

    @patch("hik_gateway.views.get_shared_gateway_client")
    def test_tenant_can_read_own_events(self, gateway):
        gateway.return_value.acs_event_search.return_value = {"AcsEvent":{"InfoList":[]}}
        response = self.client.post("/api/hikgateway/acs-events/", {"dev_index":"IDX-A","tenant":"tpp-a"}, format="json")
        self.assertEqual(response.status_code, 200)
        gateway.assert_called_once_with(tenant_code="tpp-a")

    @patch("hik_gateway.views.dispatch_hik_devices_to_core_devices")
    @patch("hik_gateway.views.sync_gateway_devices")
    def test_sync_is_scoped_to_active_tenant(self, sync, dispatch):
        sync.return_value = 1
        dispatch.return_value = 1
        result = self.client.post("/api/hikgateway/sync-devices/", {"tenant_code": "tpp-a"}, format="json")
        self.assertEqual(result.status_code, 200)
        sync.assert_called_once_with(self.a)
        dispatch.assert_called_once_with(tenant=self.a)

    @patch("hik_gateway.views.sync_gateway_devices")
    def test_sync_cannot_target_foreign_tenant(self, sync):
        result = self.client.post("/api/hikgateway/sync-devices/", {"tenant_code": "tpp-b"}, format="json")
        self.assertEqual(result.status_code, 403)
        sync.assert_not_called()
