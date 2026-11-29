from django.contrib.auth.models import User
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase


@override_settings(ROOT_URLCONF="accounts.tests.urls")
class AccountProfilePreferenceTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="profile-preferences", first_name="Alicia", last_name="García", email="alicia@example.test"
        )
        self.other = User.objects.create_user(username="other-profile")
        self.client.force_authenticate(self.user)
        self.url = "/api/v1/auth/user"

    def test_preferences_update_current_profile_and_clear_custom_name(self):
        result = self.client.patch(
            self.url,
            {
                "profile_nickname": "  林小雨  ",
                "profile_language": "es",
                "profile_timezone": "Europe/Madrid",
                "id": self.other.pk,
                "email": "other@example.test",
            },
            format="json",
        )
        self.assertEqual(result.status_code, status.HTTP_200_OK)
        fresh = self.client.get(self.url).data
        self.assertEqual(fresh["display_name"], "林小雨")
        self.assertEqual(fresh["profile"]["nickname"], "林小雨")
        self.assertEqual(fresh["profile"]["language"], "es")
        self.assertEqual(fresh["profile"]["timezone"], "Europe/Madrid")
        self.assertEqual(fresh["email"], "alicia@example.test")
        self.other.profile.refresh_from_db()
        self.assertEqual(self.other.profile.nickname, "")
        reset = self.client.patch(self.url, {"profile_nickname": ""}, format="json")
        self.assertEqual(reset.status_code, status.HTTP_200_OK)
        self.assertEqual(reset.data["display_name"], "Alicia García")
        self.assertEqual(reset.data["profile"]["timezone"], "Europe/Madrid")

    def test_invalid_timezone_and_overlong_name_do_not_change_profile(self):
        result = self.client.patch(
            self.url,
            {"profile_nickname": "雨" * 31, "profile_timezone": "Invalid/City", "profile_language": "es"},
            format="json",
        )
        self.assertEqual(result.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("profile_timezone", result.data)
        self.assertIn("profile_nickname", result.data)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.nickname, "")
        self.assertEqual(self.user.profile.timezone, "Asia/Shanghai")
        self.assertNotEqual(self.user.profile.language, "es")
