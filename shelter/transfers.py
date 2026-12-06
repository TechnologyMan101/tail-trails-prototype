"""Private, resumable uploads. Confirmed offsets survive transient request failures."""

import hashlib
import logging
from pathlib import Path
from uuid import UUID
from django.conf import settings
from django.core.exceptions import ValidationError, PermissionDenied
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.utils import timezone
from django.utils.datastructures import MultiValueDict
from .models import UploadTransfer, User


def discard_locked(transfer):
    files = [
        (p.content.name, p.content.storage) for p in transfer.files.all() if p.content
    ]
    transfer.delete()

    def remove():
        for name, storage in files:
            try:
                storage.delete(name)
            except OSError:
                logging.getLogger(__name__).exception("Temporary upload cleanup failed")

    transaction.on_commit(remove)


def cleanup_transfers(limit=None):
    ids = list(
        UploadTransfer.objects.filter(expires_at__lte=timezone.now()).values_list(
            "pk", flat=True
        )[:limit]
    )
    for pk in ids:
        with transaction.atomic():
            transfer = (
                UploadTransfer.objects.select_for_update()
                .filter(pk=pk, expires_at__lte=timezone.now())
                .first()
            )
            if transfer:
                discard_locked(transfer)
    return len(ids)


def get_locked(user, token, purpose=None):
    try:
        token = UUID(str(token))
    except (ValueError, TypeError):
        raise ValidationError(
            "This upload reference is invalid. Select the files again."
        )
    transfer = (
        UploadTransfer.objects.select_for_update().filter(pk=token, user=user).first()
    )
    if not transfer or transfer.expires_at <= timezone.now():
        raise ValidationError(
            "This upload has expired or is unavailable. Select the files again."
        )
    if purpose and transfer.purpose != purpose:
        raise ValidationError("This upload belongs to a different image workflow.")
    if transfer.purpose != "photos" and not (
        user.role == User.Role.ADMIN or user.is_superuser
    ):
        raise PermissionDenied
    return transfer


def transfer_status(transfer):
    return {
        "id": str(transfer.pk),
        "state": transfer.state,
        "expires_at": transfer.expires_at.isoformat(),
        "server_now": timezone.now().isoformat(),
        "chunk_size": settings.UPLOAD_CHUNK_SIZE_MB * 1024 * 1024,
        "files": [
            {"id": str(p.pk), "name": p.filename, "size": p.size, "offset": p.received}
            for p in transfer.files.order_by("position")
        ],
    }


def uploaded_file(part):
    return UploadedFile(
        file=part.content.open("rb"),
        name=part.filename,
        content_type=part.content_type,
        size=part.size,
    )


def request_files(request, purpose="photos", field="photos", *, allow_unfinished=True):
    token = request.POST.get("upload_token")
    if not token:
        return request.FILES, None
    transfer = get_locked(request.user, token, purpose)
    if transfer.state == "consumed":
        if transfer.result.get("form_path") != request.path_info:
            raise ValidationError("This upload was already saved from a different form.")
        return MultiValueDict(), transfer
    if not allow_unfinished:
        return MultiValueDict(), None
    if transfer.state != "ready":
        raise ValidationError("Wait for all files to finish uploading before saving.")
    if request.FILES:
        raise ValidationError(
            "Choose either an uploaded batch or new files, then try again."
        )
    staged = []
    try:
        for part in transfer.files.order_by("position"):
            staged.append(uploaded_file(part))
    except OSError as exc:
        for upload in staged:
            upload.close()
        raise ValidationError(
            "The temporary images are unavailable. Discard this upload and select the files again."
        ) from exc
    files = MultiValueDict({field: staged})
    # Request.close closes every staged file handle as it does normal multipart files.
    request._files = files
    return files, transfer


def consume(transfer, request, response):
    if transfer is None:
        return
    transfer.state = "consumed"
    transfer.result = {"form_path": request.path_info, "response": response}
    transfer.save(update_fields=["state", "result"])
    files = [(p.content.name, p.content.storage) for p in transfer.files.all()]
    # Keep the small receipt until expiry so a lost final response can be replayed.
    transaction.on_commit(
        lambda: [storage.delete(name) for name, storage in files if name], robust=True
    )


def append_chunk(part, offset, data, digest):
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValidationError("Part of the upload didn’t arrive intact. Try again with the same files.")
    path = Path(part.content.path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if part.received and (not path.exists() or path.stat().st_size < part.received):
        raise ValidationError(
            "Stored upload data is incomplete. Select the files again."
        )
    if offset < part.received:
        if offset + len(data) > part.received:
            raise ValidationError("The upload has changed since this attempt started. Try again with the same files.")
        with path.open("rb") as stream:
            stream.seek(offset)
            if stream.read(len(data)) != data:
                raise ValidationError(
                    "The file doesn’t match the part that was already uploaded. Select the original file or start a new upload."
                )
        return
    if offset != part.received or offset + len(data) > part.size:
        raise ValidationError(
            "We couldn’t verify where to resume the upload. Try again with the same files."
        )
    with path.open("r+b" if path.exists() else "w+b") as stream:
        # A filesystem write can precede a rolled-back database update.
        stream.truncate(part.received)
        stream.seek(part.received)
        stream.write(data)
        stream.flush()
        import os

        os.fsync(stream.fileno())
    part.received += len(data)
    part.save(update_fields=["received"])
