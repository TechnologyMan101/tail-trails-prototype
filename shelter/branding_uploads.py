"""Private, expiring branding uploads; final submission contains references only."""

import logging
from pathlib import Path
from uuid import UUID
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile, File
from django.db import transaction
from django.utils import timezone
from .models import BrandingUploadSession, PendingBrandingUpload, Organization
from .branding_images import (
    validate_branding_upload,
    branding_preview_bytes,
    process_branding_asset,
    delete_branding_asset,
)

SESSION_KEY = "branding_upload_session"
KINDS = ("logo", "banner", "favicon")


def remove_files(files):
    for name, storage in files:
        try:
            storage.delete(name)
        except OSError:
            logging.getLogger(__name__).exception(
                "Unable to remove a temporary branding file."
            )


def discard_locked(session):
    files = [
        (field.name, field.storage)
        for upload in session.uploads.all()
        for field in (upload.original, upload.preview)
        if field
    ]
    session.delete()
    transaction.on_commit(lambda: remove_files(files))


def cleanup_expired_branding_sessions(limit=None):
    ids = list(
        BrandingUploadSession.objects.filter(
            expires_at__lte=timezone.now()
        ).values_list("pk", flat=True)[:limit]
    )
    removed = 0
    for pk in ids:
        with transaction.atomic():
            session = (
                BrandingUploadSession.objects.select_for_update()
                .filter(pk=pk, expires_at__lte=timezone.now())
                .first()
            )
            if session:
                discard_locked(session)
                removed += 1
    return removed


def current_session(request, lock=False):
    try:
        pk = UUID(str(request.session.get(SESSION_KEY, "")))
    except (ValueError, TypeError):
        return None
    query = (
        BrandingUploadSession.objects.select_for_update()
        if lock
        else BrandingUploadSession.objects
    )
    return query.filter(pk=pk, user=request.user).first()


@transaction.atomic
def start_session(request):
    cleanup_expired_branding_sessions(limit=25)
    session = current_session(request, lock=True)
    if session is None:
        session = BrandingUploadSession.objects.create(user=request.user)
        request.session[SESSION_KEY] = str(session.pk)
    return session


@transaction.atomic
def discard_session(request):
    session = current_session(request, lock=True)
    if session:
        discard_locked(session)
    request.session.pop(SESSION_KEY, None)


def stage_upload(request, kind, upload):
    validate_branding_upload(upload, kind)
    upload.seek(0)
    raw = upload.read()
    transparent = kind != "banner"
    preview = branding_preview_bytes(raw, transparent=transparent)
    session = current_session(request)
    if session is None:
        session = start_session(request)
    created = []
    try:
        with transaction.atomic():
            session = (
                BrandingUploadSession.objects.select_for_update()
                .filter(pk=session.pk, user=request.user)
                .first()
            )
            if session is None or timezone.now() >= session.expires_at:
                raise ValidationError(
                    "Image editing expired. Discard changes and select your images again."
                )
            pending = PendingBrandingUpload(
                session=session,
                kind=kind,
                original_filename=Path(upload.name.replace("\\", "/")).name[:255],
            )
            pending.original.save(
                pending.original_filename, ContentFile(raw), save=False
            )
            created.append((pending.original.name, pending.original.storage))
            pending.preview.save(
                "preview.png" if transparent else "preview.jpg", ContentFile(preview), save=False
            )
            created.append((pending.preview.name, pending.preview.storage))
            pending.save()
            return pending
    except Exception:
        remove_files(created)
        raise


def save_branding_form(request, form):
    """Commit settings and crops together; leave drafts intact on validation errors."""
    old_names = set()
    org = None
    try:
        with transaction.atomic():
            org = Organization.objects.select_for_update().get(pk=form.instance.pk)
            old_names = {
                field.name
                for kind in KINDS
                for field in (getattr(org, kind), getattr(org, f"{kind}_original"))
                if field
            }
            session = current_session(request, lock=True)
            changed = any(
                form.cleaned_data.get(f"{kind}_upload")
                or form.cleaned_data.get(f"{kind}_pending_token")
                or form.cleaned_data.get(f"{kind}_remove")
                or (form.cleaned_data.get(f"{kind}_crop") or {})
                != (getattr(org, f"{kind}_crop") or {})
                for kind in KINDS
            )
            if changed and session and timezone.now() >= session.expires_at:
                raise ValidationError(
                    "Image editing expired. Discard changes and select your images again."
                )
            pending = {}
            for kind in KINDS:
                token = form.cleaned_data.get(f"{kind}_pending_token")
                if token:
                    asset = (
                        PendingBrandingUpload.objects.filter(
                            pk=token,
                            kind=kind,
                            session=session,
                            session__user=request.user,
                            session__expires_at__gt=timezone.now(),
                        ).first()
                        if session
                        else None
                    )
                    if asset is None:
                        raise ValidationError(
                            "An image upload expired or is unavailable. Discard image changes and select it again."
                        )
                    pending[kind] = asset
            for kind in KINDS:
                crop = form.cleaned_data.get(f"{kind}_crop") or {}
                if form.cleaned_data.get(f"{kind}_remove"):
                    delete_branding_asset(org, kind)
                elif kind in pending:
                    asset = pending[kind]
                    try:
                        with asset.original.open("rb") as source:
                            process_branding_asset(
                                org,
                                kind,
                                upload=File(source, name=asset.original_filename),
                                crop=crop,
                            )
                    except OSError as exc:
                        raise ValidationError(
                            "The uploaded image is unavailable. Discard image changes and select it again."
                        ) from exc
                elif form.cleaned_data.get(f"{kind}_upload"):
                    process_branding_asset(
                        org, kind, upload=form.cleaned_data[f"{kind}_upload"], crop=crop
                    )
                elif getattr(org, f"{kind}_original") and crop != (
                    getattr(org, f"{kind}_crop") or {}
                ):
                    process_branding_asset(org, kind, crop=crop)
            for name in ("name", "primary_color", "secondary_color"):
                setattr(org, name, form.cleaned_data[name])
            org.save(update_fields=["name", "primary_color", "secondary_color"])
            if session:
                discard_locked(session)
        request.session.pop(SESSION_KEY, None)
        return org
    except Exception:
        if org is not None:
            files = [
                (field.name, field.storage)
                for kind in KINDS
                for field in (getattr(org, kind), getattr(org, f"{kind}_original"))
                if field and field.name not in old_names
            ]
            remove_files(files)
        raise
