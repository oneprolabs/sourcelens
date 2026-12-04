"""
Custom adapters for django-allauth.

These adapters customize the default behavior of allauth
to fit our OAuth registration flow requirements.

Key Features:
1. Auto-signup for OAuth users (no confirmation form)
2. Email-based account linking (existing emails auto-connect to OAuth)
3. Custom redirect to JWT token generation view
4. Automatic Profile creation for new and existing users
5. Username generation for users without usernames

OAuth Flow:
User authenticates with Google → allauth creates/links account →
Custom adapter redirects to /accounts/oauth/callback/ →
OAuthCallbackRedirectView generates JWT tokens →
Redirects to frontend with tokens in URL parameters
"""

import logging
import uuid

from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import SignupClosedException
from allauth.socialaccount.adapter import (
    DefaultSocialAccountAdapter
)
from django.contrib.auth import get_user_model
from django.conf import settings
from django.db import transaction

from .models import Profile
from .services.registration import provision_signup_tenant
from .services.registration_policy import RegistrationUnavailable, enrollment_tenant


logger = logging.getLogger(__name__)


class CustomAccountAdapter(DefaultAccountAdapter):
    """Keep direct allauth signup from bypassing verified enrollment."""

    def is_open_for_signup(self, request):
        """Require new users to use invitation, email verification or verified OAuth."""
        return False


class CustomSocialAccountAdapter(DefaultSocialAccountAdapter):
    """
    Custom social account adapter for OAuth users.
    Handles business logic for user creation, profile setup, and redirects.
    """

    @staticmethod
    def _verified_signup_email(sociallogin):
        """Require a provider-verified address matching the account being created."""
        email = (sociallogin.user.email or "").strip().lower()
        return email if email and any(
            address.verified and address.email.strip().lower() == email for address in sociallogin.email_addresses
        ) else None

    def is_open_for_signup(self, request, sociallogin):
        """Allow new OAuth accounts only under the public enrollment policy."""
        email = self._verified_signup_email(sociallogin)
        if email is None:
            return False
        try:
            enrollment_tenant(email)
        except RegistrationUnavailable:
            return False
        return True

    def is_auto_signup_allowed(self, request, sociallogin):
        """
        Allow automatic signup for OAuth users.
        This prevents allauth from showing the signup form.
        """
        return True

    def get_login_redirect_url(self, request):
        """
        Redirect to custom OAuth callback view after login.

        The custom view will generate JWT tokens and redirect to frontend.
        """
        return settings.LOGIN_REDIRECT_URL

    def get_signup_redirect_url(self, request):
        """
        Redirect to custom OAuth callback view after signup.

        This prevents allauth from showing Django template signup form.
        The custom view will generate JWT tokens and redirect to frontend.
        """
        return settings.LOGIN_REDIRECT_URL

    def _extract_names_from_oauth_data(self, provider, data, user):
        """
        Extract first_name and last_name from OAuth provider data.

        Different providers use different field names:
        - Google: given_name, family_name
        - GitHub/Facebook/etc: name (needs to be split)
        - django-allauth may have already populated these fields

        Returns:
            tuple: (first_name, last_name) or (None, None) if not available
        """
        provider_field_map = {
            'google': {
                'first_name': 'given_name',
                'last_name': 'family_name',
            },
        }

        if provider in provider_field_map:
            field_map = provider_field_map[provider]
            first_name = data.get(field_map['first_name'], '').strip()
            first_name = first_name or None

            last_name = ''
            if field_map.get('last_name'):
                last_name = data.get(field_map['last_name'], '').strip()
            last_name = last_name or None

            return (first_name, last_name)

        if not user.first_name and not user.last_name:
            full_name = data.get('name', '').strip()
            if full_name:
                name_parts = full_name.split(None, 1)
                if len(name_parts) >= 2:
                    return (name_parts[0], name_parts[1])
                elif len(name_parts) == 1:
                    return (name_parts[0], None)

        return (user.first_name or None, user.last_name or None)

    def _update_user_names(self, user, first_name, last_name):
        """
        Update user's first_name and last_name if they differ.

        Returns:
            bool: True if any name was updated, False otherwise
        """
        updated_fields = []
        updated = False

        if first_name and user.first_name != first_name:
            user.first_name = first_name
            updated_fields.append('first_name')
            updated = True
            logger.info(
                f"Updated first_name for user "
                f"{user.email or 'new'}: {first_name}"
            )

        if last_name and user.last_name != last_name:
            user.last_name = last_name
            updated_fields.append('last_name')
            updated = True
            logger.info(
                f"Updated last_name for user "
                f"{user.email or 'new'}: {last_name}"
            )

        if updated and user.pk and updated_fields:
            user.save(update_fields=updated_fields)

        return updated

    def populate_user(self, request, sociallogin, data):
        """
        Populate user with OAuth data.
        Generate a unique username if not provided.

        Syncs first_name and last_name for both new and existing users
        to keep data up-to-date from OAuth provider.

        OAuth providers typically provide:
        - Google: given_name (first_name), family_name (last_name)
        - Other providers: name (may need to be split)
        - email
        These are automatically mapped by django-allauth via
        super().populate_user(), but we ensure they are properly set.
        """
        user = super().populate_user(request, sociallogin, data)

        provider = sociallogin.account.provider
        first_name, last_name = self._extract_names_from_oauth_data(
            provider, data, user
        )

        if provider == 'google':
            logger.info(
                f"Google OAuth user data: "
                f"given_name={data.get('given_name', 'N/A')}, "
                f"family_name={data.get('family_name', 'N/A')}, "
                f"email={data.get('email', 'N/A')}"
            )

        self._update_user_names(user, first_name, last_name)

        if not user.username or user.username == '':
            email = data.get('email', '')
            if email:
                base_username = email.split('@')[0]
            else:
                base_username = f"user_{uuid.uuid4().hex[:8]}"

            username = base_username
            counter = 1
            User = get_user_model()

            while User.objects.filter(username=username).exists():
                username = f"{base_username}_{counter}"
                counter += 1

            user.username = username
            logger.info(f"Generated username: {username}")

        return user

    def pre_social_login(self, request, sociallogin):
        """
        Called after OAuth authentication but before login processing.
        Create Profile for existing users if needed.

        This is necessary because signals only trigger on user creation
        (created=True), not when existing users log in via OAuth.
        """
        user = sociallogin.user

        if user.pk:
            Profile.objects.get_or_create(
                user=user,
                defaults={
                    'registration_completed': False
                }
            )

    @transaction.atomic
    def save_user(self, request, sociallogin, form=None):
        """Enroll a new OAuth identity under the same rules as email signup."""
        if not self.is_open_for_signup(request, sociallogin):
            raise SignupClosedException()
        user = super().save_user(request, sociallogin, form)

        if not self._verified_signup_email(sociallogin):
            raise SignupClosedException()
        profile, _ = Profile.objects.get_or_create(user=user)
        try:
            provision_signup_tenant(user, profile.language, profile.timezone)
        except RegistrationUnavailable as error:
            raise SignupClosedException() from error
        profile.registration_completed = True
        profile.save(update_fields=["registration_completed"])

        logger.info(
            f"OAuth user created: {user.email} "
            f"(provider: {sociallogin.account.provider})"
        )

        return user
