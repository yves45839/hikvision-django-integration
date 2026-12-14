from django.db import transaction

from devices.models import Device as CoreDevice
from hik_gateway.models import Device as GatewayDevice
from hik_gateway.services.device_registry import claim_conflicts


def _dispatch_one(hik_device: GatewayDevice) -> bool:
    # An inventory refresh may not create or reassign a device claim.
    if claim_conflicts(hik_device.tenant, hik_device.dev_index, hik_device.serial_number):
        return False
    with transaction.atomic():
        core = CoreDevice.objects.select_for_update().filter(
            tenant=hik_device.tenant,
            dev_index=hik_device.dev_index,
            serial_number=hik_device.serial_number,
        ).first()
        if core is None:
            return False
        core.device_id = hik_device.device_id
        core.protocol = hik_device.protocol_type or "ISUP"
        core.status = hik_device.status if hik_device.status in {"online", "offline"} else "unknown"
        if not core.name:
            core.name = hik_device.device_name
        core.save(update_fields=["device_id", "protocol", "status", "name"])
    return True


def dispatch_hik_devices_to_core_devices(*, tenant=None) -> int:
    devices = GatewayDevice.objects.select_related("tenant").all()
    if tenant is not None:
        devices = devices.filter(tenant=tenant)
    return sum(int(_dispatch_one(device)) for device in devices.iterator())
