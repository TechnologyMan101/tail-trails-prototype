"""Small authenticated requests, owner-bound offsets, checksums and retries."""

import json
import re
from pathlib import Path
from uuid import UUID, uuid4
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST, require_GET
from django.views.decorators.cache import never_cache
from .views import roles
from .models import Animal, UploadTransfer, UploadTransferFile, User
from .listing import staff_user
from .photo_batches import existing_originals
from .transfers import (
    cleanup_transfers,
    get_locked,
    transfer_status,
    append_chunk,
    uploaded_file,
    discard_locked,
)
from .images import PhotoDuplicates, validate_photo_upload, SUPPORTED_PHOTO_EXTENSIONS
from .branding_images import validate_branding_upload, BRANDING_EXTENSIONS


def error(exc, status=400):
    return JsonResponse(
        {
            "error": " ".join(exc.messages)
            if isinstance(exc, ValidationError)
            else str(exc)
        },
        status=status,
    )


@roles("Administrator", "Employee", "Volunteer")
@require_POST
@never_cache
def photo_duplicates(request, pk):
    staff = staff_user(request.user)
    animals = Animal.objects.all() if staff else Animal.objects.filter(is_archived=False)
    animal = get_object_or_404(animals, pk=pk)
    try:
        raw = request.read(4097)
        if len(raw) > 4096:
            return error("Photo checksum list is too large.", 413)
        data = json.loads(raw)
        files = data["files"]
        removals = data.get("exclude_bank", [])
        if not isinstance(files, list) or not 1 <= len(files) <= 20:
            raise ValueError
        if not isinstance(removals, list) or len(removals) > 20 or any(
            type(pk) is not int or not 0 < pk < 2**63 for pk in removals
        ):
            raise ValueError
        if any(
            not isinstance(file, dict)
            or type(file.get("size")) is not int
            or not 0 < file["size"] <= settings.MAX_PHOTO_SIZE_MB * 1024 * 1024
            or not isinstance(file.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", file["sha256"])
            for file in files
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError):
        return error("Invalid photo checksum list.")
    # A hash alone cannot prove possession. Do not expose unpublished bank matches
    # to volunteers. The save path still checks the uploaded bytes against the bank.
    duplicates = PhotoDuplicates(existing_originals(
        animal,
        contributor=None if staff else request.user,
        exclude_bank=removals if staff else (),
        public_bank_only=not staff,
    ))
    return JsonResponse({
        "duplicates": [
            index for index, file in enumerate(files)
            if duplicates.matches_original(file["size"], file["sha256"])
        ],
    })


@roles("Administrator", "Employee", "Volunteer")
@require_POST
@never_cache
def start(request):
    try:
        raw = request.read(65537)
        if len(raw) > 65536:
            return error("There’s too much information for one upload. Select fewer files and try again.", 413)
        data = json.loads(raw)
        token = UUID(str(data.get("id", "")))
        purpose = data.get("purpose")
        if purpose not in {"photos", "logo", "banner", "favicon"}:
            raise ValidationError("We couldn’t identify what these images are for. Reopen the form and try again.")
        if purpose != "photos" and not (
            request.user.role == User.Role.ADMIN or request.user.is_superuser
        ):
            return error("Only administrators can change branding.", 403)
        manifest = data.get("files", [])
        if not isinstance(manifest, list) or not 1 <= len(manifest) <= (
            20 if purpose == "photos" else 1
        ):
            raise ValidationError(
                "Choose between one and 20 photos, or one branding image."
            )
        normalized = []
        for entry in manifest:
            name = str(entry.get("name", "")).replace("\\", "/").rsplit("/", 1)[-1]
            size = entry.get("size")
            suffix = Path(name).suffix.lower()
            extensions = (
                SUPPORTED_PHOTO_EXTENSIONS
                if purpose == "photos"
                else BRANDING_EXTENSIONS[purpose]
            )
            if not name or len(name) > 255 or suffix not in extensions:
                raise ValidationError(
                    "Choose a supported image format with a valid filename."
                )
            maximum = (
                (
                    settings.MAX_PHOTO_SIZE_MB
                    if purpose == "photos"
                    else settings.BRANDING_MAX_SIZE_MB
                )
                * 1024
                * 1024
            )
            if suffix == ".svg":
                maximum = min(maximum, 512 * 1024)
            if type(size) is not int or not 0 < size <= maximum:
                raise ValidationError(
                    f"{name} exceeds the file size limit or is empty."
                )
            normalized.append(
                {"name": name, "size": size, "type": str(entry.get("type", ""))[:100]}
            )
        cleanup_transfers(limit=25)
        with transaction.atomic():
            # Serialize per-owner session count and prevent simultaneous quota bypass.
            User.objects.select_for_update().get(pk=request.user.pk)
            existing = (
                UploadTransfer.objects.select_for_update().filter(pk=token).first()
            )
            if existing:
                if (
                    existing.user_id != request.user.pk
                    or existing.purpose != purpose
                    or existing.manifest != normalized
                ):
                    return error("The temporary upload doesn’t match the selected files. Select the files again to start a new upload.", 409)
                if existing.expires_at > timezone.now():
                    return JsonResponse(transfer_status(existing))
                discard_locked(existing)
            if (
                UploadTransfer.objects.filter(
                    user=request.user, state__in=["open", "ready"]
                ).count()
                >= 3
            ):
                raise ValidationError(
                    "Finish or cancel an active upload before starting another."
                )
            transfer = UploadTransfer.objects.create(
                id=token, user=request.user, purpose=purpose, manifest=normalized
            )
            for i, entry in enumerate(normalized):
                UploadTransferFile.objects.create(
                    transfer=transfer,
                    filename=entry["name"],
                    size=entry["size"],
                    content_type=entry["type"],
                    position=i,
                    content=f"private-originals/transfers/{transfer.pk.hex}/{uuid4().hex}.part",
                )
            return JsonResponse(transfer_status(transfer), status=201)
    except ValidationError as exc:
        return error(exc)
    except (ValueError, TypeError, AttributeError):
        return error("We couldn’t read the upload request. Select your files again and retry.")


@roles("Administrator", "Employee", "Volunteer")
@require_GET
@never_cache
@transaction.atomic
def status(request, transfer_id):
    try:
        return JsonResponse(transfer_status(get_locked(request.user, transfer_id)))
    except ValidationError as exc:
        return error(exc, 410)


@roles("Administrator", "Employee", "Volunteer")
@require_POST
@never_cache
@transaction.atomic
def chunk(request, transfer_id, file_id):
    try:
        transfer = get_locked(request.user, transfer_id)
        if transfer.state == "consumed":
            return error("This upload has already been saved. Select the files again if you want to start a new upload.", 409)
        part = transfer.files.select_for_update().filter(pk=file_id).first()
        if part is None:
            return error("This temporary file is no longer available. Select your files again and retry.", 404)
        limit = settings.UPLOAD_CHUNK_SIZE_MB * 1024 * 1024
        data = request.read(limit + 1)
        if not data or len(data) > limit:
            return error("We couldn’t receive part of the upload. Select the files again and retry.", 413)
        offset = int(request.headers.get("Upload-Offset", "-1"))
        append_chunk(part, offset, data, request.headers.get("Upload-Checksum", ""))
        return JsonResponse({"offset": part.received})
    except ValidationError as exc:
        return error(exc, 409)
    except ValueError:
        return error("We couldn’t verify where to resume the upload. Try again with the same files.", 409)
    except OSError:
        return error(
            "We couldn’t store the upload right now. Try again later or contact an administrator if the problem continues.",
            507,
        )


@roles("Administrator", "Employee", "Volunteer")
@require_POST
@never_cache
@transaction.atomic
def complete(request, transfer_id):
    try:
        transfer = get_locked(request.user, transfer_id)
        if transfer.state != "open":
            return JsonResponse(transfer_status(transfer))
        for part in transfer.files.all():
            if part.received != part.size:
                raise ValidationError("Some files have not finished uploading.")
            with uploaded_file(part) as upload:
                if transfer.purpose == "photos":
                    validate_photo_upload(upload)
                else:
                    validate_branding_upload(upload, transfer.purpose)
        transfer.state = "ready"
        transfer.save(update_fields=["state"])
        return JsonResponse(transfer_status(transfer))
    except ValidationError as exc:
        return error(exc)
    except OSError:
        return error(
            "The temporary upload is unavailable. Cancel and select the files again.",
            410,
        )


@roles("Administrator", "Employee", "Volunteer")
@require_POST
@never_cache
@transaction.atomic
def discard(request, transfer_id):
    try:
        transfer = get_locked(request.user, transfer_id)
        if transfer.state == "consumed":
            return error(
                "This upload has already been saved. No saved images were discarded.",
                409,
            )
        discard_locked(transfer)
        return JsonResponse({"discarded": True})
    except ValidationError as exc:
        return error(exc, 410)
