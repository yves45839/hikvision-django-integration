# Secure Point staging — temporary Galon Mail relay

The approved temporary sender is noreply@mail.proalarme.ci. The verified domain belongs to Aria TEST; do not claim, transfer, or remove it. Use a separate mail-only API key issued in that project, not its general-purpose key. Store it only in Secure Point's secret store and confirm that the running Compute service receives the secret securely. Never print or commit it.

Staging configuration after secure key injection:
- EMAIL_BACKEND=config.galon_mail.GalonMailBackend
- DEFAULT_FROM_EMAIL=noreply@mail.proalarme.ci
- EMAIL_HOST_USER= (empty for this API adapter)
- GALON_MAIL_SENDER_DOMAIN=mail.proalarme.ci
- PROALARME_MAIL_API_KEY: secret environment variable
- FRONTEND_AUTH_BASE_URL=https://secure-point-staging-8419dbad.vm.galon.page

The adapter uses the documented HTTPS POST /v1/emails endpoint, and treats only accepted job receipts as submission success. Delivery is not guaranteed by job acceptance. Unit tests use a fake provider and must never send real messages. No dependencies were added (requests is already installed).

Release checks: inject secret securely, verify the service sees its presence without showing its value, send a user-requested verification retry, verify delivery status, and complete signup verification through the normal UI. Do not activate unverified accounts manually. Attachments are explicitly not supported by this adapter. Before production, use a dedicated verified domain and credential for Secure Point.
