"""Exercise the public failure redirect for OAuth callbacks."""

from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from rest_framework.test import APIRequestFactory, force_authenticate

from accounts.models import Profile
from accounts.views.oauth import CompleteGoogleSetupView, OAuthCallbackRedirectView


@override_settings(FRONTEND_URL="https://app.example")
class OAuthCallbackFeedbackTests(SimpleTestCase):
    """Keep callback diagnostics on the server."""

    def test_token_failure_redirects_to_actionable_login_error(self):
        request = RequestFactory().get("/accounts/oauth/callback/")
        request.user = SimpleNamespace(is_authenticated=True, email="test@example.com")
        with (
            patch("accounts.views.oauth.RefreshToken.for_user", side_effect=RuntimeError("INTERNAL_CONFIG=/example")),
            self.assertLogs("accounts.views.oauth", level="ERROR"),
        ):
            response = OAuthCallbackRedirectView.as_view()(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "https://app.example/auth/oauth/error")

    def test_anonymous_callback_uses_the_same_public_error_page(self):
        request = RequestFactory().get("/accounts/oauth/callback/")
        request.user = SimpleNamespace(is_authenticated=False)
        with self.assertLogs("accounts.views.oauth", level="WARNING"):
            response = OAuthCallbackRedirectView.as_view()(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "https://app.example/auth/oauth/error")


class OAuthSetupFeedbackTests(TestCase):
    """Return a public setup failure even when an internal service fails."""

    def test_setup_response_omits_exception_details(self):
        user = User.objects.create_user(username="external-user", email="test@example.com")
        Profile.objects.update_or_create(user=user, defaults={"registration_completed": False})
        request = APIRequestFactory().post(
            "/api/v1/auth/oauth/complete-setup",
            {"virtual_email_username": "external-member", "language": "en-US", "timezone": "UTC"},
            format="json",
        )
        force_authenticate(request, user=user)
        with (
            patch.object(user, "save", side_effect=RuntimeError("INTERNAL_CONFIG=/example")),
            self.assertLogs("accounts.views.oauth", level="ERROR"),
        ):
            response = CompleteGoogleSetupView.as_view()(request)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.data["error_code"], "OAUTH_SETUP_FAILED")
        self.assertNotIn("error_detail", response.data)
        self.assertNotIn("INTERNAL_CONFIG", str(response.data))
