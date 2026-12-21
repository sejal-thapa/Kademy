"""DRF permission classes for Kademy."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

if TYPE_CHECKING:
    from rest_framework.views import APIView


class IsVerifiedUser(BasePermission):
    """Allow access only to authenticated users whose email is verified."""

    message = "Verify your email address before accessing this resource."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and getattr(user, "is_active", False)
            and getattr(user, "is_email_verified", False)
        )
