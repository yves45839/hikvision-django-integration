# Secure Point — Hikvision TPP / ISUP 5.0 staging
The existing Hik Device Gateway provided through Hikvision TPP is the bridge between terminals and LR Time. Devices register to that gateway over ISUP 5.0; LR Time uses its authenticated ISAPI API. The TPP portal is not itself the gateway endpoint.

Required authorized gateway configuration:
- HIK_DEVICE_GATEWAY_BASE_URL: actual API URL, not the TPP portal
- HIK_DEVICE_GATEWAY_USERNAME and HIK_DEVICE_GATEWAY_PASSWORD: dedicated integration credential stored securely
- Actual ISUP server address and registration port from the gateway administrator
- Unique device EhomeID and device-specific registration key
- Verified event callback authentication and source before enabling the staging webhook

Only explicitly registered core devices are synchronized. Existing unassigned gateway devices require administrator reconciliation. Registration is pending until the gateway reports the real online/offline status. No physical equipment is registered, rebooted or reconfigured by these changes.

Acceptance: configure the authorized test gateway; use a designated test terminal; confirm online via deviceList; confirm registry mapping; test a synthetic employee and pointage, deduplication and recovery after controlled outage. The staging public webhook remains blocked until the source and authentication are verified.
