"""Staff-only per-animal history. No global account/activity audit stream."""

from .models import AnimalChange


def snapshot(animal):
    return {
        field.name: str(getattr(animal, field.attname))
        if getattr(animal, field.attname) is not None
        else ""
        for field in animal._meta.concrete_fields
        if field.name not in {"id", "created_at", "updated_at", "weight_input_unit", "height_input_unit"}
    }


def record_change(animal, actor, before=None, action="Profile updated", details=None):
    changes = details or []
    if before is not None:
        after = snapshot(animal)
        changes += [
            {
                "field": str(animal._meta.get_field(key).verbose_name).capitalize(),
                "before": before.get(key, ""),
                "after": value,
            }
            for key, value in after.items()
            if value != before.get(key, "")
        ]
    if changes:
        AnimalChange.objects.create(
            animal=animal, actor=actor, action=action, details=changes
        )
