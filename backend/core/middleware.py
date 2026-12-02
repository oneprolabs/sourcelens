"""
Custom middleware for the core application.
"""
import logging
from uuid import uuid4

from django.conf import settings
from django.utils.cache import patch_cache_control

logger = logging.getLogger(__name__)


class ApiServerErrorRequestIdMiddleware:
    """Attach an opaque reference to API server errors and log the same reference."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path_info.startswith("/api/") and 500 <= response.status_code < 600:
            request_id = uuid4().hex
            response["X-Request-ID"] = request_id
            patch_cache_control(response, no_store=True)
            logger.error(
                "API server error: request_id=%s status=%s route=%s",
                request_id,
                response.status_code,
                getattr(request.resolver_match, "route", None) or "unresolved",
            )
        return response


class LanguageCodeMappingMiddleware:
    """
    Middleware to map browser language codes to Django language codes.

    Uses LANGUAGE_CODE_MAPPING from settings to dynamically map
    browser language codes (e.g., zh-CN) to Django language codes
    (e.g., zh-hans). This allows browsers to send various language
    code formats while Django uses standardized language codes.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        # Get mapping from settings, default to empty dict if not defined
        self.language_mapping = getattr(
            settings,
            'LANGUAGE_CODE_MAPPING',
            {}
        )

    def __call__(self, request):
        # Get language from Accept-Language header
        accept_language = request.META.get('HTTP_ACCEPT_LANGUAGE', '')

        # Parse Accept-Language header and map if needed
        # Format: "zh-CN,zh;q=0.9,en;q=0.8"
        if accept_language and self.language_mapping:
            # Split by comma and get the first language
            parts = accept_language.split(',')
            first_part = parts[0].strip()
            first_lang = first_part.lower()
            # Remove quality value if present (e.g., "zh-cn;q=0.9" -> "zh-cn")
            first_lang = first_lang.split(';')[0].strip()

            # Map to Django language code if needed
            mapped_lang = self.language_mapping.get(first_lang)
            if mapped_lang:
                # Replace the first language code in Accept-Language header
                # Keep the rest of the header intact
                quality_part = first_part.split(';', 1)
                if len(quality_part) > 1:
                    # Keep quality value if present
                    new_first_part = f"{mapped_lang};{quality_part[1]}"
                else:
                    new_first_part = mapped_lang

                # Reconstruct Accept-Language header
                remaining_parts = ','.join(parts[1:]) if len(parts) > 1 else ''
                new_accept_language = (
                    f"{new_first_part},{remaining_parts}".rstrip(',')
                )
                request.META['HTTP_ACCEPT_LANGUAGE'] = new_accept_language

        response = self.get_response(request)
        return response
