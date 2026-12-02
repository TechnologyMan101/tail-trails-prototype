"""Serialize editor claims and writes on the resource row."""

import hashlib
import json
from datetime import timedelta
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .listing import staff_user
from .models import Animal, EditLease, Organization, User


LEASE_SECONDS = 120
LOST_MESSAGE = "Your editing lock has ended. Copy any unsaved changes, then reload before editing again."


def resource_key(target):
    return f"{target._meta.model_name}:{target.pk}"


def revision(target):
    values = [str(getattr(target, field.attname)) for field in target._meta.concrete_fields]
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def editor_context(request, target, lease=None, *, read_only=False):
    if target is None:
        return {}
    return {
        "edit_lease_url": reverse("edit_lease", args=[target._meta.model_name, target.pk]),
        "edit_lease_revision": revision(target),
        "edit_lease_token": str(lease.token) if lease else "",
        "edit_lease_lost": request.method == "POST" and lease is None,
        "edit_lease_read_only": read_only,
        "edit_lease_message": LOST_MESSAGE,
    }


def owned_by(lease, request, token):
    return (
        lease is not None
        and lease.owner_id == request.user.pk
        and lease.session_key == request.session.session_key
        and str(lease.token) == token
    )


def active_lease(request, target):
    """Call after locking the resource row, and keep that lock until commit."""
    lease = EditLease.objects.filter(resource=resource_key(target)).first()
    token = request.headers.get("X-Edit-Lease") or request.POST.get("edit_lease_token")
    if owned_by(lease, request, token) and lease.expires_at > timezone.now():
        return lease
    return None


def lock_lost_response():
    return JsonResponse({"edit_lock_lost": True, "error": LOST_MESSAGE}, status=409)


def has_available_owner(lease, now):
    return lease and lease.expires_at > now and lease.owner.is_active


@login_required
@require_POST
@never_cache
@transaction.atomic
def edit_lease(request, scope, pk):
    if scope == "animal" and staff_user(request.user):
        model = Animal
    elif scope == "organization" and (
        request.user.is_superuser or request.user.role == User.Role.ADMIN
    ):
        model = Organization
    elif scope in {"animal", "organization"}:
        raise PermissionDenied
    else:
        raise Http404

    action = request.POST.get("action")
    try:
        token = str(UUID(request.POST.get("token", "")))
    except ValueError:
        return JsonResponse({"error": "Invalid editing token."}, status=400)
    if action not in {"acquire", "renew", "release"}:
        return JsonResponse({"error": "Invalid editing action."}, status=400)
    if not request.session.session_key:
        raise PermissionDenied

    target = get_object_or_404(model.objects.select_for_update(), pk=pk)
    key = resource_key(target)
    lease = EditLease.objects.select_related("owner").filter(resource=key).first()
    ours = owned_by(lease, request, token)
    now = timezone.now()
    if action == "release":
        if ours:
            lease.delete()
        return JsonResponse({"released": ours})
    if action == "renew":
        if not ours or not has_available_owner(lease, now):
            return lock_lost_response()
    elif has_available_owner(lease, now) and not ours:
        message = (
            "You already have this editor open in another tab."
            if lease.owner_id == request.user.pk
            else f"{lease.owner.full_name} is editing this record."
        )
        return JsonResponse({"error": message}, status=409)
    elif not ours or not has_available_owner(lease, now):
        if request.POST.get("revision") != revision(target):
            return JsonResponse({
                "stale": True,
                "error": "This record changed while you were opening it. Reload to edit the latest version.",
            }, status=409)
    EditLease.objects.update_or_create(
        resource=key,
        defaults={
            "owner": request.user,
            "session_key": request.session.session_key,
            "token": token,
            "expires_at": now + timedelta(seconds=LEASE_SECONDS),
        },
    )
    return JsonResponse({"lease_seconds": LEASE_SECONDS})
