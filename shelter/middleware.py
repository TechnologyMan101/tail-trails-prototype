from django.shortcuts import redirect
from django.urls import reverse
from .models import Installation


class SetupRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.installation = Installation.current()
        if not request.installation.is_complete:
            allowed = {reverse("setup"), reverse("logout"), reverse("healthz")}
            if (
                request.installation.first_admin_id
                and not request.user.is_authenticated
            ):
                allowed.add(reverse("login"))
            if request.path_info not in allowed and not request.path_info.startswith(
                "/static/"
            ):
                return redirect("setup")
        return self.get_response(request)


class MeasurementUnitsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings
        from .measurements import COOKIE_NAME, UNITS

        response = self.get_response(request)
        selected = request.GET.get("units")
        if selected in UNITS:
            response.set_cookie(
                COOKIE_NAME,
                selected,
                max_age=365 * 24 * 60 * 60,
                samesite="Lax",
                secure=settings.SESSION_COOKIE_SECURE,
                path="/",
            )
        return response
