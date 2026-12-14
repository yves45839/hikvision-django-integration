from unittest.mock import patch
from django.test import TestCase, override_settings
from devices.models import Device as CoreDevice
from hik_gateway.models import Device as HikDevice, Gateway
from hik_gateway.services.device_sync import sync_gateway_devices, sync_all_gateways
from hik_gateway.services.device_dispatch import dispatch_hik_devices_to_core_devices
from tenants.models import Tenant


@override_settings(HIK_DEVICE_GATEWAY_BASE_URL="https://synthetic.example.test", HIK_DEVICE_GATEWAY_USERNAME="synthetic", HIK_DEVICE_GATEWAY_PASSWORD="synthetic")
class SharedTPPRegistryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Tenant.objects.create(code="tpp-a", name="A")
        cls.b = Tenant.objects.create(code="tpp-b", name="B")
        cls.empty = Tenant.objects.create(code="tpp-empty", name="Empty")
        cls.ca = CoreDevice.objects.create(tenant=cls.a, serial_number="EHOME-A", dev_index="IDX-A", status="pending")
        cls.cb = CoreDevice.objects.create(tenant=cls.b, serial_number="EHOME-B", dev_index="IDX-B", status="pending")

    def inventory(self):
        return {"SearchResult": {"MatchList": [
            {"Device": {"devIndex": "IDX-A", "EhomeParams": {"EhomeID": "EHOME-A"}, "serialNumber": "PHYSICAL-A", "devStatus": "online"}},
            {"Device": {"devIndex": "IDX-B", "EhomeParams": {"EhomeID": "EHOME-B"}, "devStatus": "offline"}},
            {"Device": {"devIndex": "IDX-UNCLAIMED", "EhomeParams": {"EhomeID": "EHOME-UNCLAIMED"}, "devStatus": "online"}},
        ]}}

    @patch("hik_gateway.services.device_sync.get_shared_gateway_client")
    def test_sync_never_imports_unassigned_or_other_tenant(self, client):
        client.return_value.device_list_all.return_value = self.inventory()
        self.assertEqual(sync_gateway_devices(self.empty), 0)
        client.assert_not_called()
        self.assertEqual(sync_gateway_devices(self.a), 1)
        self.assertEqual(list(HikDevice.objects.values_list("dev_index", flat=True)), ["IDX-A"])
        self.assertEqual(Gateway.objects.get(tenant=self.a).password, "")
        self.assertEqual(sync_gateway_devices(self.b), 1)
        self.assertEqual(dispatch_hik_devices_to_core_devices(), 2)
        self.ca.refresh_from_db()
        self.cb.refresh_from_db()
        self.assertEqual(self.ca.status, "online")
        self.assertEqual(self.cb.status, "offline")

    def test_dispatch_cannot_reassign_existing_device(self):
        gw = Gateway.objects.create(tenant=self.b, base_url="https://synthetic.example.test", username="synthetic", password="synthetic")
        HikDevice.objects.create(gateway=gw, tenant=self.b, serial_number="EHOME-A", dev_index="IDX-A", status="online")
        self.assertEqual(dispatch_hik_devices_to_core_devices(), 0)
        self.ca.refresh_from_db()
        self.assertEqual(self.ca.tenant_id, self.a.pk)
        self.assertEqual(self.ca.status, "pending")

    def test_dispatch_never_auto_claims_unassigned_device(self):
        gw = Gateway.objects.create(tenant=self.b, base_url="https://synthetic.example.test", username="synthetic", password="synthetic")
        HikDevice.objects.create(gateway=gw, tenant=self.b, serial_number="EHOME-NEW", dev_index="IDX-NEW", status="online")
        self.assertEqual(dispatch_hik_devices_to_core_devices(), 0)
        self.assertFalse(CoreDevice.objects.filter(dev_index="IDX-NEW").exists())

    @patch("hik_gateway.services.device_sync.sync_gateway_devices")
    def test_global_sync_only_registered_active_tenants(self, sync):
        sync.return_value = 0
        sync_all_gateways()
        self.assertSetEqual({x.args[0].pk for x in sync.call_args_list}, {self.a.pk, self.b.pk})
