"""Correlate Django API failures without reusing caller-supplied identifiers."""

from django.http import JsonResponse
from django.test import SimpleTestCase, override_settings
from django.urls import path


def unavailable(request, slug):
    """Return a controlled failure without changing its body in middleware."""

    return JsonResponse({"detail": "unavailable"}, status=503)


def succeeds(request):
    """Return a successful API response."""

    return JsonResponse({"ok": True})


urlpatterns = [
    path("api/fixture/<slug:slug>/", unavailable),
    path("api/ok/", succeeds),
    path("fixture/<slug:slug>/", unavailable),
]


@override_settings(ROOT_URLCONF=__name__, CORS_ALLOWED_ORIGINS=["https://ui.example.test"])
class ApiErrorRequestIdTests(SimpleTestCase):
    def test_failure_identifier_is_new_and_logged_without_caller_data(self):
        url = "/api/fixture/private-slug/?question=private-query"
        with self.assertLogs("core.middleware", level="ERROR") as captured:
            first = self.client.get(url, HTTP_X_REQUEST_ID="caller-value", HTTP_ORIGIN="https://ui.example.test")
            second = self.client.get(url)

        for response, log in zip((first, second), captured.output, strict=True):
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"detail": "unavailable"})
            request_id = response["X-Request-ID"]
            self.assertRegex(request_id, r"^[0-9a-f]{32}$")
            self.assertIn(request_id, log)
            self.assertIn("503", log)
            self.assertIn("api/fixture/<slug:slug>/", log)
            self.assertNotRegex(log, r"private-slug|private-query|caller-value")
            self.assertIn("no-store", response["Cache-Control"])
        self.assertNotEqual(first["X-Request-ID"], second["X-Request-ID"])
        self.assertIn("x-request-id", first["Access-Control-Expose-Headers"].lower())

    def test_non_failures_and_non_api_pages_have_no_diagnostic_header(self):
        self.assertFalse(self.client.get("/api/ok/").has_header("X-Request-ID"))
        self.assertFalse(self.client.get("/fixture/outside/").has_header("X-Request-ID"))
