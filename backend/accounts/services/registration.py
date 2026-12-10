"""
Registration service for handling user registration operations.
"""

import hashlib
import logging
import re
import secrets
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from accounts.models import (
    DEFAULT_ANSWER_LANGUAGE,
    Profile,
    Tenant,
    TenantMembership,
    normalize_answer_language,
)
from accounts.services.registration_policy import enrollment_tenant

logger = logging.getLogger(__name__)


def signup_username(email):
    """Use one unique initial username for signups and invitations."""
    return email if len(email) <= 150 else "invited_" + hashlib.sha256(email.encode()).hexdigest()


def _lock_or_create_signup_user(email):
    """Lock the existing email identity, or reserve its initial username."""
    users = User.objects.select_for_update(no_key=True)
    matching_users = users.filter(email__iexact=email)
    if (user := matching_users.first()) is not None:
        return user, False

    try:
        user, created = users.get_or_create(
            username=signup_username(email), defaults={"email": email, "password": make_password(None)}
        )
    except IntegrityError:
        # The conflicting row can be renamed before get_or_create retries its username lookup.
        if (user := matching_users.first()) is not None:
            return user, False
        raise

    if created:
        # The email lookup can miss an uncommitted signup whose username changes before our insert.
        if (existing_user := matching_users.exclude(pk=user.pk).first()) is not None:
            # Discard only the unused row inserted by this transaction.
            user.delete()
            return existing_user, False
    return user, created


def _is_unclaimed_signup(user, profile):
    """Allow a signup placeholder to be claimed without inheriting account privileges."""
    return not (
        user.is_staff
        or user.is_superuser
        or user.has_usable_password()
        or profile.platform_role != Profile.PlatformRole.NONE
        or user.socialaccount_set.exists()
        or user.groups.exists()
        or user.user_permissions.exists()
        or hasattr(user, "membership")
    )


def provision_signup_tenant(user, language, timezone_str):
    """Apply the current policy while provisioning a verified new account."""
    tenant = enrollment_tenant(user.email, lock=True)
    role = TenantMembership.Role.MEMBER
    if tenant is None:
        tenant_uuid = uuid4()
        tenant = Tenant.objects.create(
            uuid=tenant_uuid,
            slug=f"workspace-{tenant_uuid.hex}",
            name=user.email.split("@", 1)[0][:200],
            contact_email=user.email,
            default_language=language if language in {"zh-CN", "en-US"} else "en-US",
            timezone=timezone_str if timezone_str in {"Asia/Shanghai", "UTC"} else "Asia/Shanghai",
        )
        role = TenantMembership.Role.TENANT_ADMIN
    TenantMembership.objects.create(
        tenant=tenant, user=user, role=role, joined_at=timezone.now()
    )


def check_username_uniqueness(username):
    """
    Check if username is unique.

    Note: This is a placeholder. If you have EmailAlias or similar
    functionality, implement the uniqueness check here.
    For now, we just check if User.username is unique.
    """
    return not User.objects.filter(username=username).exists()


class RegistrationService:
    """
    Service class for handling user registration operations.
    Provides atomic operations for creating users with complete
    configuration.
    """

    @staticmethod
    def generate_registration_token() -> str:
        """
        Generate a secure random token for registration verification.

        Returns:
            str: A secure random token (64 characters)
        """
        return secrets.token_urlsafe(48)

    @staticmethod
    def calculate_token_expiry():
        """
        Calculate token expiration datetime.

        Returns:
            datetime: Token expiration datetime
        """
        return (
            timezone.now() +
            timedelta(hours=settings.REGISTRATION_TOKEN_EXPIRY_HOURS)
        )

    @staticmethod
    def is_token_valid(token: str, expires_at) -> bool:
        """
        Check if registration token is still valid.

        Args:
            token: Registration token
            expires_at: Token expiration datetime

        Returns:
            bool: True if token is valid, False otherwise
        """
        if not token or not expires_at:
            return False

        return timezone.now() < expires_at

    @staticmethod
    def validate_virtual_email_alias(alias: str) -> tuple[bool, str]:
        """
        Validate virtual email alias format and uniqueness.

        Format requirements:
        - Length: 3-64 characters
        - Characters: letters, numbers, dots, underscore, hyphen
        - Must start with letter or number
        - Must end with letter or number
        - Cannot start or end with dot

        Args:
            alias: Virtual email alias to validate

        Returns:
            tuple: (is_valid, error_message)
                - (True, '') if valid
                - (False, error_message) if invalid
        """
        if not alias:
            return False, 'Alias cannot be empty'

        if len(alias) < 3 or len(alias) > 64:
            return (
                False,
                'Alias must be between 3 and 64 characters'
            )

        if alias.startswith('.') or alias.endswith('.'):
            return (
                False,
                'Username cannot start or end with a dot'
            )

        pattern = r'^[a-zA-Z0-9][a-zA-Z0-9._-]*[a-zA-Z0-9]$'
        if len(alias) == 3:
            pattern = r'^[a-zA-Z0-9.]{3}$'

        if not re.match(pattern, alias):
            return (
                False,
                'Alias must start and end with letter or number, '
                'and can only contain letters, numbers, dots, '
                'underscores, and hyphens'
            )

        if not check_username_uniqueness(alias):
            return False, 'This virtual email is already taken'

        return True, ''

    @staticmethod
    def lock_pending_registration(token: str) -> Profile:
        """Lock the user first, then check the current link and membership under that lock."""
        user = User.objects.select_for_update(no_key=True, of=("self",)).get(
            profile__registration_token=token, is_active=True
        )
        profile = Profile.objects.get(
            user=user, registration_token=token, registration_completed=False, user__membership__isnull=True
        )
        profile.user = user
        return profile

    @staticmethod
    @transaction.atomic
    def complete_pending_registration(
        profile: Profile, password: str, username: str, language: str, timezone_str: str
    ) -> User:
        """Finish signup in place while the caller holds the pending user's lock."""
        user = profile.user
        if not _is_unclaimed_signup(user, profile):
            raise ValueError("ACCOUNT_REGISTRATION_UNAVAILABLE")

        is_valid, error_msg = RegistrationService.validate_virtual_email_alias(username)
        if not is_valid:
            raise ValueError(f"Invalid virtual email username: {error_msg}")
        if User.objects.filter(email__iexact=user.email).exclude(pk=user.pk).exists():
            raise ValueError("Email already exists")

        user.username = username
        user.set_password(password)
        user.save(update_fields=["username", "password"])

        language = normalize_answer_language(language)
        profile.registration_completed = True
        profile.registration_token = None
        profile.registration_token_expires = None
        profile.language = language
        profile.timezone = timezone_str
        profile.save(
            update_fields=[
                "registration_completed",
                "registration_token",
                "registration_token_expires",
                "language",
                "timezone",
            ]
        )

        provision_signup_tenant(user, language, timezone_str)
        return user

    @staticmethod
    @transaction.atomic
    def create_registration_token(
        email: str,
        language: str
    ) -> tuple[str, Profile]:
        """
        Create or update a registration token for email registration.

        Creates a temporary user and profile with registration token
        if user doesn't exist. Updates token if user exists but
        registration is not completed.

        Args:
            email: User's email address
            language: User's preferred language

        Returns:
            tuple: (token, profile)

        Raises:
            ValueError: If user exists and registration is completed
        """
        email = email.lower().strip()
        enrollment_tenant(email)
        language = normalize_answer_language(language)
        token = RegistrationService.generate_registration_token()
        expires_at = (
            timezone.now() +
            timedelta(
                hours=settings.REGISTRATION_TOKEN_EXPIRY_HOURS
            )
        )

        user, _ = _lock_or_create_signup_user(email)
        if user.email.lower() != email or not user.is_active or hasattr(user, "membership"):
            raise ValueError("ACCOUNT_REGISTRATION_UNAVAILABLE")

        if user.is_staff or user.has_usable_password() or user.socialaccount_set.exists():
            raise ValueError("ACCOUNT_REGISTRATION_UNAVAILABLE")

        profile, profile_created = Profile.objects.get_or_create(
            user=user,
            defaults={
                'registration_completed': False,
                'registration_token': token,
                'registration_token_expires': expires_at,
                'language': language
            }
        )

        if not profile_created:
            profile.registration_token = token
            profile.registration_token_expires = expires_at
            profile.language = language
            profile.save()

        if profile.registration_completed:
            raise ValueError(
                'User already exists and registration is completed'
            )

        if profile_created:
            logger.info(
                f"Created profile for user: {user.username} "
                f"(email: {email})"
            )
        else:
            logger.info(
                f"Updated registration token for user: {user.username} "
                f"(email: {email})"
            )

        return token, profile

    @staticmethod
    @transaction.atomic
    def get_or_create_otp_user(
        email: str,
        language: str = DEFAULT_ANSWER_LANGUAGE,
        timezone_str: str = 'Asia/Shanghai',
    ) -> User:
        """
        Return an existing user by email or auto-provision a new one.

        Used by the email verification-code login flow. Newly created
        users follow the current registration policy and have no usable password. The
        profile is marked as registration_completed so the frontend does
        not push them into the password onboarding wizard.

        Args:
            email: User's email address
            language: Preferred user language
            timezone_str: User's timezone

        Returns:
            User: The existing or newly created user
        """
        email = email.lower().strip()
        language = normalize_answer_language(language)
        user, user_created = _lock_or_create_signup_user(email)
        if user.email.lower() != email or not user.is_active:
            raise PermissionDenied("ACCOUNT_INACTIVE")
        if not isinstance(timezone_str, str) or len(timezone_str) > 50:
            timezone_str = "Asia/Shanghai"

        profile, created = Profile.objects.get_or_create(
            user=user,
            defaults={
                'registration_completed': True,
                'language': language,
                'timezone': timezone_str,
            },
        )
        pending_registration = (
            not profile.registration_completed
            and bool(profile.registration_token)
            and _is_unclaimed_signup(user, profile)
        )
        if user_created or pending_registration:
            provision_signup_tenant(user, language, timezone_str)
        if not created:
            update_fields = []
            if user_created or pending_registration:
                profile.language = language
                profile.timezone = timezone_str
                update_fields.extend(['language', 'timezone'])
                user.profile = profile
            if not profile.registration_completed:
                profile.registration_completed = True
                profile.registration_token = None
                profile.registration_token_expires = None
                update_fields.extend(
                    [
                        'registration_completed',
                        'registration_token',
                        'registration_token_expires',
                    ]
                )
            if update_fields:
                profile.save(update_fields=update_fields)

        return user

    @staticmethod
    def verify_registration_token(token: str) -> tuple[bool, Profile]:
        """
        Verify registration token validity and expiration.

        Args:
            token: Registration token to verify

        Returns:
            tuple: (is_valid, profile)
                - (True, profile) if valid
                - (False, None) if invalid or expired
        """
        try:
            profile = Profile.objects.get(
                registration_token=token,
                registration_completed=False
            )

            if (
                profile.registration_token_expires and
                profile.registration_token_expires < timezone.now()
            ):
                logger.warning(
                    f"Registration token expired for user: "
                    f"{profile.user.username}"
                )
                return False, None

            return True, profile

        except Profile.DoesNotExist:
            logger.warning(
                f"Registration token not found or already used: {token}"
            )
            return False, None
