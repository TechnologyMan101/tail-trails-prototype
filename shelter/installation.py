"""One-time initialization services. All writes serialize on the singleton row."""

import hashlib
import hmac
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import Animal, Installation, Organization, User


def setup_code(installation):
    return hmac.new(
        settings.SECRET_KEY.encode(),
        f"tail-trails-setup:{installation.nonce}".encode(),
        hashlib.sha256,
    ).hexdigest()


def authorized_setup(request, installation):
    proof = request.session.get("setup_authorized", "")
    return bool(proof) and hmac.compare_digest(proof, setup_code(installation))


def locked_installation():
    Installation.current()
    return Installation.objects.select_for_update().get(pk=1)


def require_unused(installation):
    if installation.is_complete:
        raise ValidationError("This instance has already been set up.")


@transaction.atomic
def complete_demo_setup():
    installation = locked_installation()
    require_unused(installation)
    if installation.mode == Installation.Mode.PRODUCTION:
        raise ValidationError(
            "Production setup has been selected. Demo data cannot be added."
        )
    if User.objects.exists() or Animal.objects.exists():
        raise ValidationError("Demo setup requires an empty instance.")
    from .demo import seed_demo_records

    seed_demo_records()
    installation.mode = Installation.Mode.DEMO
    installation.completed_at = timezone.now()
    installation.save(update_fields=["mode", "completed_at"])


@transaction.atomic
def select_production_setup():
    installation = locked_installation()
    require_unused(installation)
    if installation.mode:
        raise ValidationError(
            "A setup option has already been selected. Continue the current setup."
        )
    if User.objects.exists() or Animal.objects.exists():
        raise ValidationError("New instance setup requires an empty database.")
    installation.mode = Installation.Mode.PRODUCTION
    installation.save(update_fields=["mode"])


@transaction.atomic
def create_first_admin(form):
    installation = locked_installation()
    require_unused(installation)
    if (
        installation.mode != Installation.Mode.PRODUCTION
        or installation.first_admin_id
        or User.objects.exists()
    ):
        raise ValidationError(
            "The first administrator has already been created or production setup is not active."
        )
    user = form.save(commit=False)
    user.email = form.cleaned_data["email"].lower()
    user.username = user.email
    user.role = User.Role.ADMIN
    user.is_active = True
    user.set_password(form.cleaned_data["password"])
    user.save()
    installation.first_admin = user
    installation.save(update_fields=["first_admin"])
    return user


@transaction.atomic
def complete_production_setup(user, name):
    installation = locked_installation()
    require_unused(installation)
    if (
        installation.mode != Installation.Mode.PRODUCTION
        or installation.first_admin_id != user.pk
        or user.role != User.Role.ADMIN
    ):
        raise ValidationError("Sign in as the first administrator to finish setup.")
    name = name.strip()
    if not name or len(name) > 160:
        raise ValidationError("Enter an organization name of up to 160 characters.")
    Organization.objects.create(name=name)
    installation.completed_at = timezone.now()
    installation.save(update_fields=["completed_at"])
