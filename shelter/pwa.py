from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import Organization


@require_safe
@never_cache
def manifest(request):
    organization = Organization.objects.first()
    scope = reverse("home")
    return JsonResponse(
        {
            "id": scope,
            "name": organization.name if organization else "Tail Trails",
            "short_name": "Tail Trails",
            "start_url": scope,
            "scope": scope,
            "display": "standalone",
            "theme_color": organization.primary_color if organization else "#245C4A",
            "background_color": "#fbfcfa",
            "icons": [
                {
                    "src": static(f"pwa-{size}.png"),
                    "sizes": f"{size}x{size}",
                    "type": "image/png",
                    "purpose": "any maskable",
                }
                for size in (192, 512)
            ],
        },
        content_type="application/manifest+json",
    )


@require_safe
@never_cache
def worker(request):
    return render(
        request, "pwa_worker.js", {"build": settings.APP_VERSION},
        content_type="text/javascript",
    )


@require_safe
@never_cache
def offline(request):
    return render(request, "pwa_offline.html")
