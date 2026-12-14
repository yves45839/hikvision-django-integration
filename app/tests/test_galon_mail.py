from unittest.mock import Mock, patch

import requests
from django.core.mail import EmailMessage, EmailMultiAlternatives, send_mail
from django.test import SimpleTestCase, override_settings

from config.galon_mail import GalonMailBackend, GalonMailError
from tenants.auth_views import _send_auth_email


@override_settings(
    GALON_MAIL_API_KEY="unit-test-value-not-a-real-key",
    GALON_MAIL_SENDER_DOMAIN="mail.proalarme.ci",
    DEFAULT_FROM_EMAIL="noreply@mail.proalarme.ci",
    EMAIL_HOST_USER="",
    EMAIL_TIMEOUT=10,
)
class GalonMailBackendTests(SimpleTestCase):
    def message(self):
        return EmailMessage(
            "Synthetic verification", "Synthetic test content",
            "noreply@mail.proalarme.ci", ["recipient@example.test"],
        )

    def accepted_response(self):
        response = Mock(status_code=202)
        response.json.return_value = {"job": {"id": "synthetic-job", "status": "queued"}}
        return response

    @patch("config.galon_mail.requests.post")
    def test_verified_domain_payload_and_accepted_job(self, post):
        post.return_value = self.accepted_response()
        self.assertEqual(GalonMailBackend().send_messages([self.message()]), 1)
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.galon.ai/v1/emails")
        self.assertEqual(kwargs["json"]["from_email"], "noreply@mail.proalarme.ci")
        self.assertEqual(kwargs["json"]["to_email"], "recipient@example.test")
        self.assertFalse(kwargs["allow_redirects"])
        self.assertTrue(kwargs["headers"]["Idempotency-Key"].startswith("secure-point-"))

    @patch("config.galon_mail.requests.post")
    def test_html_alternative_is_transmitted(self, post):
        post.return_value = self.accepted_response()
        message = EmailMultiAlternatives(
            "Synthetic", "Text", "noreply@mail.proalarme.ci", ["recipient@example.test"]
        )
        message.attach_alternative("<p>Synthetic</p>", "text/html")
        self.assertEqual(GalonMailBackend().send_messages([message]), 1)
        self.assertEqual(post.call_args.kwargs["json"]["html"], "<p>Synthetic</p>")

    @override_settings(GALON_MAIL_API_KEY="")
    @patch("config.galon_mail.requests.post")
    def test_missing_key_fails_without_request(self, post):
        with self.assertRaises(GalonMailError):
            GalonMailBackend().send_messages([self.message()])
        post.assert_not_called()

    @patch("config.galon_mail.requests.post")
    def test_other_sender_rejected_locally(self, post):
        message = self.message()
        message.from_email = "noreply@example.test"
        with self.assertRaises(GalonMailError):
            GalonMailBackend().send_messages([message])
        post.assert_not_called()

    @patch("config.galon_mail.requests.post")
    def test_provider_error_does_not_expose_response_body(self, post):
        post.return_value = Mock(status_code=403, text="private provider detail")
        with self.assertRaisesMessage(GalonMailError, "HTTP 403") as caught:
            GalonMailBackend().send_messages([self.message()])
        self.assertNotIn("private provider detail", str(caught.exception))

    @patch("config.galon_mail.requests.post")
    def test_transport_failure_respects_fail_silently(self, post):
        post.side_effect = requests.Timeout("private transport detail")
        self.assertEqual(GalonMailBackend(fail_silently=True).send_messages([self.message()]), 0)
        with self.assertRaises(GalonMailError):
            GalonMailBackend().send_messages([self.message()])

    @patch("config.galon_mail.requests.post")
    def test_failed_job_is_not_success(self, post):
        response = self.accepted_response()
        response.json.return_value = {"job": {"id": "synthetic-job", "status": "failed"}}
        post.return_value = response
        with self.assertRaises(GalonMailError):
            GalonMailBackend().send_messages([self.message()])

    @patch("tenants.auth_views.send_mail", return_value=0)
    def test_auth_helper_does_not_report_zero_as_sent(self, mailer):
        with self.assertRaisesMessage(RuntimeError, "did not accept"):
            _send_auth_email(to_email="recipient@example.test", subject="Synthetic", body="Test")
