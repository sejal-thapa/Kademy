"""Core URL routes."""

from django.urls import path

from apps.core.views import health_check

urlpatterns = [
    path("healthz", health_check, name="healthz"),
]
