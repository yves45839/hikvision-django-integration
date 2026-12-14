from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase
from devices.models import Device
from tenants.models import Tenant, TenantMembership, TenantRole


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class TPPOnboardingTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tenant = Tenant.objects.create(code="test-tpp", name="Test TPP", is_domain_verified=True)
        cls.operator = get_user_model().objects.create_user(username="test-operator", password="synthetic")
        cls.viewer = get_user_model().objects.create_user(username="test-viewer", password="synthetic")
        TenantMembership.objects.create(user=cls.operator, tenant=cls.tenant, role=TenantRole.OPERATOR)
        TenantMembership.objects.create(user=cls.viewer, tenant=cls.tenant, role=TenantRole.VIEWER)

    def payload(self):
        return {"tenant_code": self.tenant.code, "sn": "EHOME-TEST", "ehome_key": "synthetic-test", "dev_name": "Test terminal"}

    @patch("devices.views.get_shared_gateway_client")
    def test_registered_is_not_online_and_no_callback_reconfiguration(self, gateway):
        gateway.return_value.add_device.return_value = {"DeviceOutList": {"Device": {"status": "success", "devIndex": "IDX-TEST"}}}
        self.client.force_authenticate(self.operator)
        response = self.client.post("/api/devices/onboard/", self.payload(), format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(Device.objects.get(dev_index="IDX-TEST").tenant, self.tenant)
        gateway.return_value.set_http_host.assert_not_called()

    @patch("devices.views.get_shared_gateway_client")
    def test_unknown_existing_device_requires_reconciliation(self, gateway):
        gateway.return_value.add_device.return_value = {"DeviceOutList": {"Device": {"status": "failed", "subStatusCode": "deviceExist", "devIndex": "IDX-UNKNOWN"}}}
        self.client.force_authenticate(self.operator)
        response = self.client.post("/api/devices/onboard/", self.payload(), format="json")
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Device.objects.filter(dev_index="IDX-UNKNOWN").exists())

    @patch("devices.views.get_shared_gateway_client")
    def test_viewer_cannot_register_device(self, gateway):
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.post("/api/devices/onboard/", self.payload(), format="json").status_code, 403)
        gateway.assert_not_called()

    def test_direct_claim_and_identity_mutation_denied(self):
        self.client.force_authenticate(self.operator)
        result = self.client.post("/api/devices/", {"tenant": self.tenant.pk, "serial_number": "EHOME-NEW", "dev_index": "IDX-NEW"}, format="json")
        self.assertEqual(result.status_code, 403)
        core = Device.objects.create(tenant=self.tenant, owner=self.operator, serial_number="EHOME-TEST", dev_index="IDX-TEST")
        result = self.client.patch(f"/api/devices/{core.pk}/", {"dev_index": "IDX-NEW"}, format="json")
        self.assertEqual(result.status_code, 400)
        core.refresh_from_db()
        self.assertEqual(core.dev_index, "IDX-TEST")
