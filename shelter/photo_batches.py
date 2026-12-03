import json
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .images import PhotoDuplicates, store_cropped_photo
from .gallery import BANK_LIMIT
from .models import (
    Animal,
    AnimalPhoto,
    PendingPhoto,
    PhotoUploadBatch,
    Submission,
    SubmissionPhoto,
)


ACTIVE_STATUSES = (PhotoUploadBatch.Status.PENDING,)


def _delete_pending_files(batch):
    for photo in batch.photos.all():
        if photo.original:
            name, storage = photo.original.name, photo.original.storage
            transaction.on_commit(
                lambda name=name, storage=storage: storage.delete(name), robust=True
            )


def cleanup_expired_batches(limit=None):
    from .transfers import cleanup_transfers

    cleanup_transfers(limit=25)
    ids = list(
        PhotoUploadBatch.objects.filter(
            status__in=(
                PhotoUploadBatch.Status.PENDING,
                PhotoUploadBatch.Status.COMPLETED,
            ),
            expires_at__lte=timezone.now(),
        ).values_list("pk", flat=True)[:limit]
    )
    removed = 0
    for batch_id in ids:
        with transaction.atomic():
            batch = (
                PhotoUploadBatch.objects.select_for_update()
                .filter(
                    pk=batch_id,
                    status__in=(
                        PhotoUploadBatch.Status.PENDING,
                        PhotoUploadBatch.Status.COMPLETED,
                    ),
                    expires_at__lte=timezone.now(),
                )
                .first()
            )
            if not batch:
                continue
            _delete_pending_files(batch)
            batch.delete()
            removed += 1
    return removed


SUGGESTION_FIELDS = ("observations", "temperament", "good_with", "energy_level", "notes")


def existing_originals(animal, *, contributor=None, exclude_bank=(), public_bank_only=False):
    if animal is None:
        return []
    bank = animal.photos.exclude(pk__in=exclude_bank)
    if public_bank_only:
        bank = bank.filter(is_published=True)
    originals = [photo.original_image for photo in bank]
    if contributor is not None:
        originals.extend(
            photo.original_image
            for photo in SubmissionPhoto.objects.filter(
                submission__animal_id=animal.pk,
                submission__user=contributor,
                status__in=("Pending", "Approved"),
            ).exclude(original_image="")
        )
    return originals


def screen_photo_uploads(uploads, animal=None, *, contributor=None, exclude_bank=()):
    if not uploads:
        return [], 0
    duplicates = PhotoDuplicates(
        existing_originals(animal, contributor=contributor, exclude_bank=exclude_bank)
    )
    kept = [upload for upload in uploads if not duplicates.already_seen(upload)]
    return kept, len(uploads) - len(kept)


def duplicate_photo_message(count):
    return f"Ignored {count} duplicate photo{'s' if count != 1 else ''}."


def create_photo_batch(*, user, animal, workflow, uploads, form_data=None):
    if not 1 <= len(uploads) <= 20:
        raise ValidationError("Choose between one and 20 photos.")
    now = timezone.now()
    if (
        PhotoUploadBatch.objects.filter(
            user=user, status__in=ACTIVE_STATUSES, expires_at__gt=now
        ).count()
        >= 3
    ):
        raise ValidationError(
            "Finish or discard an existing photo crop before starting another upload."
        )
    created = []
    try:
        with transaction.atomic():
            batch = PhotoUploadBatch.objects.create(
                user=user,
                animal=animal,
                workflow=workflow,
                submission_data=form_data or {},
                expires_at=now
                + timedelta(minutes=max(1, settings.PHOTO_BATCH_TTL_MINUTES)),
            )
            for position, upload in enumerate(uploads):
                created.append(
                    PendingPhoto.objects.create(
                        batch=batch,
                        original=upload,
                        original_filename=upload.name.rsplit("/", 1)[-1][:255],
                        position=position,
                    )
                )
    except Exception:
        for photo in created:
            if photo.original:
                photo.original.delete(save=False)
        raise
    # Cleanup touches other transfers and batches. Run it after the caller's
    # transaction has released its animal and upload locks.
    transaction.on_commit(lambda: cleanup_expired_batches(limit=25), robust=True)
    return batch


def cancel_photo_batch(batch):
    with transaction.atomic():
        locked = PhotoUploadBatch.objects.select_for_update().get(pk=batch.pk)
        if locked.status in ACTIVE_STATUSES:
            _delete_pending_files(locked)
            locked.delete()
            return True
        return False


def _read_pending(photo):
    photo.original.open("rb")
    try:
        return photo.original.read()
    finally:
        photo.original.close()


def finalize_photo_batch(batch_id, user, crop_payload):
    created_files = []
    try:
        return _finalize_photo_batch(batch_id, user, crop_payload, created_files)
    except Exception:
        for name, storage in created_files:
            try:
                storage.delete(name)
            except OSError:
                import logging

                logging.getLogger(__name__).exception(
                    "Unable to remove rolled-back image files"
                )
        raise


def _finalize_photo_batch(batch_id, user, crop_payload, created_files):
    from .history import record_change

    unique_photos = []
    with transaction.atomic():
        batches = PhotoUploadBatch.objects.filter(pk=batch_id, user=user)
        animal_id = batches.values_list("animal_id", flat=True).get()
        # Use the same animal-before-batch order as the profile editor.
        animal = Animal.objects.select_for_update().get(pk=animal_id)
        batch = batches.select_for_update().get()
        if batch.status not in ACTIVE_STATUSES:
            raise ValidationError("This photo upload can no longer be finalized.")
        if timezone.now() >= batch.expires_at:
            raise ValidationError("This photo crop session has expired.")
        photos = list(batch.photos.select_for_update().order_by("position", "id"))
        if not photos:
            raise ValidationError("This upload batch contains no photos.")
        if batch.workflow == PhotoUploadBatch.Workflow.VOLUNTEER and animal.is_archived:
            raise ValidationError("This animal record has been archived.")
        contributor = user if batch.workflow == PhotoUploadBatch.Workflow.VOLUNTEER else None
        duplicates = PhotoDuplicates(existing_originals(animal, contributor=contributor))
        for pending in photos:
            pending.original.open("rb")
            try:
                if not duplicates.already_seen(pending.original):
                    unique_photos.append(pending)
            finally:
                pending.original.close()
        duplicate_count = len(photos) - len(unique_photos)
        batch.status = PhotoUploadBatch.Status.FINALIZING
        batch.save(update_fields=["status", "updated_at"])

        if batch.workflow == PhotoUploadBatch.Workflow.STAFF:
            if unique_photos and animal.photos.count() + len(unique_photos) > BANK_LIMIT:
                raise ValidationError(
                    f"The photo bank changed while you were cropping. It can contain no more than {BANK_LIMIT} photos. Delete bank images and try again."
                )
            start = animal.photos.count()
            created = []
            for offset, pending in enumerate(unique_photos):
                values = crop_payload.get(str(pending.pk), {})
                created.append(
                    store_cropped_photo(
                        AnimalPhoto(animal=animal, position=start + offset),
                        _read_pending(pending),
                        pending.original_filename,
                        crop=values.get("crop"),
                        orientation=values.get("orientation", "landscape"),
                    )
                )
                created_files.extend(
                    (field.name, field.storage)
                    for field in (created[-1].image, created[-1].original_image)
                    if field
                )
            if created:
                record_change(
                    animal,
                    user,
                    action="Photos added",
                    details=[
                        {
                            "field": "Gallery",
                            "before": "",
                            "after": f"Added {len(created)} unpublished photo(s) to the bank.",
                        }
                    ],
                )
            result = ("animal", animal.pk) if created else ("duplicate_staff", animal.pk)
        else:
            data = batch.submission_data
            submission = None
            if unique_photos or any(data.get(key) for key in SUGGESTION_FIELDS):
                submission = Submission.objects.create(
                    animal=animal,
                    user=user,
                    observations=data.get("observations", ""),
                    temperament=data.get("temperament", ""),
                    good_with=data.get("good_with", ""),
                    energy_level=data.get("energy_level", ""),
                    notes=data.get("notes", ""),
                )
            for pending in unique_photos:
                values = crop_payload.get(str(pending.pk), {})
                raw = _read_pending(pending)
                generated = store_cropped_photo(
                    SubmissionPhoto(submission=submission),
                    raw,
                    pending.original_filename,
                    crop=values.get("crop"),
                    orientation=values.get("orientation", "landscape"),
                )
                created_files.extend(
                    (field.name, field.storage)
                    for field in (generated.image, generated.original_image)
                    if field
                )
            result = ("submission", submission.pk if submission else None)
        batch.status = PhotoUploadBatch.Status.COMPLETED
        batch.save(update_fields=["status", "updated_at"])

        for pending in photos:
            name, storage = pending.original.name, pending.original.storage
            transaction.on_commit(
                lambda name=name, storage=storage: storage.delete(name), robust=True
            )
            pending.delete()
    return (*result, duplicate_count)


def parse_crop_payload(post_data, photos):
    payload = {}
    for photo in photos:
        raw = post_data.get(f"crop_{photo.pk}", "{}")
        try:
            crop = json.loads(raw)
            if not isinstance(crop, dict):
                raise ValueError
        except (TypeError, ValueError):
            raise ValidationError(
                f"Photo {photo.position + 1} has an invalid crop area."
            )
        orientation = post_data.get(f"orientation_{photo.pk}", "landscape")
        if orientation not in {"landscape", "portrait"}:
            raise ValidationError(
                f"Photo {photo.position + 1} has an invalid orientation."
            )
        payload[str(photo.pk)] = {"crop": crop, "orientation": orientation}
    return payload
