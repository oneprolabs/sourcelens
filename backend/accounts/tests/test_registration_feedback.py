"""Keep registration service diagnostics out of localized API responses."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile


class RegistrationFeedbackTests(TestCase):
    """Cover failure responses at the public registration boundary."""

    diagnostic = "INTERNAL_MAIL_SETTING=private-value at /private/config"

    def test_send_failure_responses_are_localized_without_service_diagnostics(self):
        for language, messages in {
            "en": ("Failed to process registration request", "Failed to send registration email"),
            "zh-CN": ("暂时无法处理注册请求", "无法发送注册邮件"),
            "es": ("No se pudo procesar la solicitud de registro", "No se pudo enviar el correo de registro"),
        }.items():
            cases = (
                (RuntimeError(self.diagnostic), "REGISTRATION_FLOW_ERROR", messages[0]),
                (None, "EMAIL_SEND_FAILED", messages[1]),
            )
            for side_effect, code, message in cases:
                with (
                    self.subTest(language=language, code=code),
                    patch(
                        "accounts.views.registration.RegistrationService.create_registration_token",
                        return_value=("test-registration-token", None),
                        side_effect=side_effect,
                    ),
                    patch(
                        "accounts.views.registration.RegistrationEmailService.send_registration_email",
                        return_value=False,
                    ),
                    self.assertLogs("accounts.views.registration", level="ERROR"),
                ):
                    response = APIClient().post(
                        "/api/v1/auth/register/send-email",
                        {"email": "new-user@example.com"},
                        format="json",
                        HTTP_ACCEPT_LANGUAGE=language,
                    )
                    self.assertEqual(response.status_code, 500)
                    self.assertEqual(response.data, {"success": False, "error": message, "error_code": code})

    def test_completion_failure_returns_only_a_public_message_and_code(self):
        user = get_user_model().objects.create_user(username="pending", email="pending@example.com")
        Profile.objects.update_or_create(
            user=user,
            defaults={
                "registration_completed": False,
                "registration_token": "test-registration-token",
                "registration_token_expires": timezone.now() + timedelta(hours=1),
            },
        )
        with (
            patch(
                "accounts.views.registration.RegistrationService.complete_pending_registration",
                side_effect=RuntimeError(self.diagnostic),
            ),
            self.assertLogs("accounts.views.registration", level="ERROR"),
        ):
            response = APIClient().post(
                "/api/v1/auth/register/complete",
                {
                    "token": "test-registration-token",
                    "password": "test7890",
                    "virtual_email_username": "pending-member",
                    "language": "en",
                    "timezone": "UTC",
                },
                format="json",
                HTTP_ACCEPT_LANGUAGE="es",
            )
        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.data,
            {"success": False, "error": "No se pudo completar el registro", "error_code": "REGISTRATION_FAILED"},
        )
