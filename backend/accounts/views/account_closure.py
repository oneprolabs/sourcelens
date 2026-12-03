"""Let a tenant member close their own account after mailbox confirmation."""

from django.core.mail import send_mail
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import AgentRestrictedJWTAuthentication
from accounts.services import otp, turnstile
from accounts.services.account_closure import check_account_closure, close_account
from accounts.services.email import get_email_delivery_options


class AccountClosureCodeInput(serializers.Serializer):
    """Accept only a six-digit confirmation code."""

    code = serializers.RegexField(r"\A[0-9]{6}\Z")


class AccountClosureCodeView(APIView):
    """Send a confirmation code exclusively to the authenticated user's mailbox."""

    authentication_classes = [AgentRestrictedJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        """Send a code to the current user if they are eligible to close their account."""
        check_account_closure(request)
        email = request.user.email
        allowed, _ = otp.can_send(email, turnstile.get_client_ip(request.META))
        if not allowed:
            return Response({"error_code": "RATE_LIMITED"}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        code = otp.generate_code()
        subject, body = {
            "zh-CN": (
                "SourceLens 账号注销验证码",
                f"你的账号注销验证码是 {code}。如果不是你本人操作，请忽略此邮件。",
            ),
            "es": (
                "Código para cerrar tu cuenta de SourceLens",
                f"Tu código es {code}. Si no lo solicitaste, ignora este mensaje.",
            ),
        }.get(
            getattr(getattr(request.user, "profile", None), "language", "en-US"),
            (
                "SourceLens account closure code",
                f"Your account closure code is {code}. Ignore this email if you did not request it.",
            ),
        )
        sender, connection = get_email_delivery_options()
        try:
            delivered = send_mail(subject, body, sender, [email], connection=connection)
        except OSError:
            delivered = 0
        if delivered != 1:
            return Response({"error_code": "DELIVERY_FAILED"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        otp.store_code(email, code, purpose=otp.ACCOUNT_CLOSURE_PURPOSE)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AccountClosureView(APIView):
    """Permanently disable the identity and its credentials without deleting tenant data."""

    authentication_classes = [AgentRestrictedJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        """Exchange an account closure code for an irreversible closure."""
        data = AccountClosureCodeInput(data=request.data)
        data.is_valid(raise_exception=True)
        error_code = close_account(request, data.validated_data["code"])
        if error_code:
            return Response({"error_code": error_code}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)
