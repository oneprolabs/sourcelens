"""
OAuth-related views.

Handles OAuth authentication flow including Google setup
and OAuth callback redirects.
"""

import logging

from django.conf import settings
from django.db import transaction
from django.shortcuts import redirect
from django.utils.translation import gettext_lazy as _
from django.views import View

from drf_spectacular.utils import extend_schema

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from ..models import Profile
from ..serializers import (
    CompleteGoogleSetupSerializer,
    SuccessResponseSerializer,
    UserDetailsSerializer,
)

logger = logging.getLogger(__name__)


class CompleteGoogleSetupView(APIView):
    """
    Complete OAuth user setup (Google, GitHub, etc.)

    After OAuth authentication, user needs to complete setup
    by providing virtual email and preferences.
    No password required since they authenticate via OAuth provider.

    Note: Despite the class name, this view handles all OAuth providers.
    The name is kept for backward compatibility.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=['auth'],
        summary=_("Complete OAuth user setup"),
        request=CompleteGoogleSetupSerializer,
        responses={200: SuccessResponseSerializer}
    )
    def post(self, request):
        """
        Complete OAuth user setup.

        Handles setup completion for all OAuth providers.
        """
        user = request.user

        try:
            profile = user.profile
        except Profile.DoesNotExist:
            profile = Profile.objects.create(user=user)

        if profile.registration_completed:
            return Response(
                {
                    'success': False,
                    'error': _(
                        'User has already completed registration'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer = CompleteGoogleSetupSerializer(
            data=request.data
        )

        if not serializer.is_valid():
            return Response(
                {
                    'success': False,
                    'errors': serializer.errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        username = serializer.validated_data['virtual_email_username']
        language = serializer.validated_data['language']
        timezone_str = serializer.validated_data['timezone']

        try:
            with transaction.atomic():
                user.username = username

                # Set password as unusable for OAuth users
                # They authenticate through Google, not password
                # If user wants password login later, they can set one
                user.set_unusable_password()
                user.save()

                profile.registration_completed = True
                profile.language = language
                profile.timezone = timezone_str
                profile.save()

                logger.info(
                    f"OAuth user {user.username} completed setup"
                )

            refresh = RefreshToken.for_user(user)

            # Use UserDetailsSerializer to get complete user info
            user_serializer = UserDetailsSerializer(user)

            return Response(
                {
                    'success': True,
                    'message': _('Setup completed successfully'),
                    'access': str(refresh.access_token),
                    'refresh': str(refresh),
                    'user': user_serializer.data
                },
                status=status.HTTP_200_OK
            )

        except Exception as e:
            error_type = type(e).__name__
            error_message = str(e)
            client_ip = request.META.get('REMOTE_ADDR', 'unknown')
            logger.error(
                f"Failed to complete OAuth setup - "
                f"IP: {client_ip}, "
                f"User: {user.username}, "
                f"Email: {user.email}, "
                f"Error: {error_type}: {error_message}",
                exc_info=True,
                extra={
                    'client_ip': client_ip,
                    'user_id': user.id,
                    'username': user.username,
                    'email': user.email,
                    'exception_type': error_type,
                    'exception_message': error_message,
                    'endpoint': 'oauth_complete_setup',
                    'error_type': 'oauth_setup_failed',
                }
            )

            # Determine error code based on exception type
            if isinstance(e, ValueError):
                error_code = 'VALIDATION_ERROR'
            elif 'UNIQUE constraint' in error_message:
                error_code = 'DUPLICATE_ENTRY'
            else:
                error_code = 'OAUTH_SETUP_FAILED'

            return Response(
                {
                    'success': False,
                    'error': _('Failed to complete setup'),
                    'error_code': error_code
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class OAuthCallbackRedirectView(View):
    """
    Generic OAuth callback redirect view.

    Generates JWT tokens for authenticated user and redirects to frontend
    with tokens in URL parameters.

    This view works for any OAuth provider (Google, GitHub, etc.)
    by using a generic callback route.

    Note: Do NOT use @login_required decorator as it causes redirect loops.
    """

    def get(self, request, *args, **kwargs):
        """
        Handle OAuth callback redirect.

        Generate JWT tokens and redirect to frontend with tokens in URL.
        """
        client_ip = request.META.get('REMOTE_ADDR', 'unknown')
        try:
            user = request.user
            if user and user.is_authenticated:
                refresh = RefreshToken.for_user(user)
                redirect_url = (
                    f"{settings.FRONTEND_URL}/auth/oauth/callback"
                    f"?access_token={refresh.access_token}"
                    f"&refresh_token={refresh}"
                )
                logger.info("OAuth callback authenticated user %s (IP: %s)", user.pk, client_ip)
                return redirect(redirect_url)

            logger.warning(
                "OAuth callback: user not authenticated (IP: %s)", client_ip
            )
        except Exception:
            logger.exception("OAuth callback failed (IP: %s)", client_ip)
        return redirect(f"{settings.FRONTEND_URL}/auth/oauth/error")
