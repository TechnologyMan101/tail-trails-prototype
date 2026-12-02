"""Private image bank, publication selection and explicit media deletion."""

from django.core.exceptions import ValidationError
from .models import AnimalPhoto
from .images import delete_photo_files

BANK_LIMIT = 20
PUBLIC_LIMIT = 5


def save_selection(animal, *, remove_ids, publish_ids, primary_id=None):
    photos = list(animal.photos.select_for_update().order_by("position", "id"))
    ids = {p.pk for p in photos}
    remove_ids = set(remove_ids)
    publish_ids = set(publish_ids)
    if not (remove_ids | publish_ids).issubset(ids):
        raise ValidationError(
            "The photo bank changed. Reload the editor and try again."
        )
    if publish_ids & remove_ids:
        raise ValidationError(
            "A photo cannot be published and deleted at the same time."
        )
    if len(publish_ids) > PUBLIC_LIMIT:
        raise ValidationError("Select no more than five photos for the public profile.")
    if primary_id and primary_id not in publish_ids:
        raise ValidationError("The cover must be one of the selected public photos.")
    kept = [p for p in photos if p.pk not in remove_ids]
    for photo in photos:
        if photo.pk in remove_ids:
            delete_photo_files(photo)
            photo.delete()
    if primary_id:
        kept.sort(key=lambda p: p.pk != primary_id)
    for position, photo in enumerate(kept):
        photo.position = position
        photo.is_published = photo.pk in publish_ids
    AnimalPhoto.objects.bulk_update(kept, ["position", "is_published"])
