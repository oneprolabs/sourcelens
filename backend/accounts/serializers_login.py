"""Preserve the existing password authentication contract behind bounded retry state."""

from dj_rest_auth.serializers import LoginSerializer
from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.serializers import TokenRefreshSerializer


class PasswordLoginSerializer(LoginSerializer):
    """Count only validated email/password requests after the Turnstile check."""

    def validate(self, attrs):
        """Expose the backend's committed retry outcome only on the public REST login."""
        try:
            return super().validate(attrs)
        except ValidationError:
            failure = getattr(self.context["request"], "password_login_failure", None)
            if failure is not None:
                raise failure
            raise


class ActiveUserTokenRefreshSerializer(TokenRefreshSerializer):
    """Require a live account before issuing a replacement access token."""

    def validate(self, attrs):
        """Reuse the active-user check used for access tokens."""
        JWTAuthentication().get_user(self.token_class(attrs["refresh"]))
        return super().validate(attrs)
