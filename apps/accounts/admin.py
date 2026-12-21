"""Django admin configuration for Kademy accounts."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):  # type: ignore[type-arg]
    list_display = ("email", "display_name", "is_email_verified", "is_staff", "created_at")
    list_filter = ("is_email_verified", "is_staff", "is_active")
    search_fields = ("email", "display_name")
    ordering = ("-created_at",)
    readonly_fields = ("created_at", "last_login", "token_version")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("display_name", "is_email_verified")}),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Security & Dates", {"fields": ("token_version", "last_login", "created_at")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "display_name", "password1", "password2", "is_email_verified"),
            },
        ),
    )
