from django.shortcuts import redirect
from django.urls import reverse
from .models import Installation


class SetupRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.installation = Installation.current()
        if (
            not request.installation.is_complete
            and request.path_info
            not in {
                reverse("setup"),
                reverse("login"),
                reverse("logout"),
                reverse("healthz"),
            }
            and not request.path_info.startswith("/static/")
        ):
            return redirect("setup")
        return self.get_response(request)
