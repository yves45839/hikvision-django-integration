"""Django transactional email adapter for the Galon Mail API.

Never expose keys, message bodies, OTPs or provider error bodies in logs.
An accepted job is a submission receipt, not proof of recipient delivery.
"""
import uuid
from email.utils import parseaddr

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class GalonMailError(RuntimeError):
    """Safe delivery-submission error."""


class GalonMailBackend(BaseEmailBackend):
    endpoint = "https://api.galon.ai/v1/emails"

    def _send_one(self, message):
        key = getattr(settings, "GALON_MAIL_API_KEY", "").strip()
        domain = getattr(settings, "GALON_MAIL_SENDER_DOMAIN", "").strip().lower()
        sender = parseaddr(message.from_email or "")[1]
        if not key or not domain:
            raise GalonMailError("Galon Mail is not configured.")
        if sender.rpartition("@")[2].lower() != domain:
            raise GalonMailError("Mail sender is not on the configured sending domain.")
        if not message.to or not message.recipients():
            return False
        if message.attachments:
            raise GalonMailError("Attachments are not supported by this transactional adapter.")

        payload = {
            "from_email": message.from_email,
            "subject": message.subject,
        }
        if len(message.to) == 1:
            payload["to_email"] = message.to[0]
        else:
            payload["to"] = list(message.to)
        if getattr(message, "content_subtype", "plain") == "html":
            payload["html"] = message.body
        else:
            payload["text"] = message.body
        for alternative in getattr(message, "alternatives", []):
            content, mimetype = alternative
            if mimetype == "text/html":
                payload["html"] = content
        if message.cc:
            payload["cc"] = list(message.cc)
        if message.bcc:
            payload["bcc"] = list(message.bcc)
        if message.reply_to:
            if len(message.reply_to) != 1:
                raise GalonMailError("Only one Reply-To address is supported.")
            payload["reply_to"] = message.reply_to[0]

        try:
            response = requests.post(
                self.endpoint,
                json=payload,
                headers={
                    "Authorization": "Bearer " + key,
                    "Accept": "application/json",
                    "Idempotency-Key": "secure-point-" + uuid.uuid4().hex,
                },
                timeout=(3, min(15, max(1, getattr(settings, "EMAIL_TIMEOUT", 15)))),
                allow_redirects=False,
            )
        except requests.RequestException:
            raise GalonMailError("Galon Mail is temporarily unreachable.") from None
        if not 200 <= response.status_code < 300:
            raise GalonMailError(f"Galon Mail rejected the submission (HTTP {response.status_code}).")
        try:
            receipt = response.json()
            job = receipt.get("job") or receipt.get("email")
            accepted = (
                isinstance(job, dict)
                and bool(job.get("id"))
                and job.get("status") in {"queued", "running", "succeeded"}
            )
        except (AttributeError, TypeError, ValueError):
            accepted = False
        if not accepted:
            raise GalonMailError("Galon Mail did not return an accepted submission.")
        return True

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages or []:
            try:
                if self._send_one(message):
                    sent += 1
            except GalonMailError:
                if not self.fail_silently:
                    raise
        return sent
