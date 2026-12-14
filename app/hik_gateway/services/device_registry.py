"""The explicitly registered core devices define ownership on a shared TPP gateway."""
from django.db.models import Q
from devices.models import Device as CoreDevice


def identity(item):
    if not isinstance(item, dict):
        return "", ""
    ehome = item.get("EhomeParams")
    ehome = ehome if isinstance(ehome, dict) else {}
    return (
        str(item.get("devIndex") or item.get("devIndexCode") or "").strip(),
        str(ehome.get("EhomeID") or item.get("serialNumber") or item.get("deviceSerialNo") or "").strip(),
    )


def registered_pairs(tenant):
    return set(CoreDevice.objects.filter(tenant=tenant).values_list("dev_index", "serial_number"))


def reported_status(item):
    if not isinstance(item, dict):
        return "unknown"
    state = str(item.get("devStatus") or item.get("status") or "").strip().lower()
    return state if state in {"online", "offline"} else "unknown"


def claim_conflicts(tenant, dev_index, serial_number):
    from hik_gateway.models import Device as HikDevice
    query = Q(dev_index=dev_index) | Q(serial_number=serial_number)
    return (
        CoreDevice.objects.filter(query).exclude(tenant=tenant, dev_index=dev_index, serial_number=serial_number).exists()
        or HikDevice.objects.filter(query).exclude(tenant=tenant, dev_index=dev_index, serial_number=serial_number).exists()
    )
