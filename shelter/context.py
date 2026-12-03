from django.conf import settings
from .branding import favicon_urls
from .models import Organization
from .measurements import preferred_units


def organization(request):
    try:
        org = Organization.objects.first()
        installation = getattr(request, "installation", None)
        return {
            "org": org,
            "measurement_units": preferred_units(request),
            "app_version": settings.APP_VERSION,
            "branding_banner_size": settings.BRANDING_BANNER_SIZE,
            "is_demo": bool(installation and installation.mode == "demo"),
            "setup_in_progress": bool(installation and not installation.is_complete),
            **(favicon_urls(org) if org else {}),
        }
    except Exception:
        return {"org": None, "app_version": settings.APP_VERSION}
