"""One authorized photo at a time, including unavailable contribution entries."""

from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET
from django.views.decorators.cache import never_cache
from .models import Animal, Submission, SubmissionPhoto
from .listing import staff_user
from .views import roles


def positive_id(value):
    try:
        number = int(value) if len(value) <= 19 else 0
        return number if 0 < number <= 2**63 - 1 else None
    except (ValueError, TypeError):
        return None


@roles("Administrator", "Employee", "Volunteer")
@require_GET
@never_cache
def photo_viewer(request):
    kind = request.GET.get("kind")
    staff = staff_user(request.user)
    raw_object = request.GET.get("object", "")
    object_id = positive_id(raw_object)
    if kind == "contribution":
        contribution = get_object_or_404(
            Submission,
            pk=object_id,
        )
        if not staff and contribution.user_id != request.user.pk:
            return JsonResponse({"error": "Photo not found."}, status=404)
        photos = contribution.photos.order_by("pk")
    elif kind == "bank" and staff:
        animal = get_object_or_404(
            Animal,
            pk=object_id,
        )
        photos = animal.photos.order_by("position", "pk")
    elif kind == "review" and staff:
        photos = SubmissionPhoto.objects.select_related("submission__animal")
        status = request.GET.get("status", "Pending")
        if status not in {"Pending", "Approved", "Rejected"}:
            status = "Pending"
        photos = photos.filter(status=status)
        photos = photos.order_by("submission__animal_id", "-pk")
        if raw_object:
            photos = photos.filter(submission__animal_id=object_id)
        animal_id = request.GET.get("animal", "")
        if animal_id:
            photos = (
                photos.filter(submission__animal_id=positive_id(animal_id))
                if positive_id(animal_id)
                else photos.none()
            )
        elif request.GET.get("animal_query"):
            query = request.GET["animal_query"].strip()[:160]
            photos = photos.filter(
                Q(submission__animal__name__icontains=query)
                | Q(submission__animal__animal_id__icontains=query)
            )
    else:
        return JsonResponse({"error": "Photo not found."}, status=404)
    total = photos.count()
    target = request.GET.get("photo")
    if target:
        photo = (
            photos.filter(pk=positive_id(target)).first()
            if positive_id(target)
            else None
        )
        if photo is None:
            return JsonResponse(
                {"error": "Image no longer available.", "total": total}, status=404
            )
        if kind == "bank":
            index = photos.filter(
                Q(position__lt=photo.position)
                | Q(position=photo.position, pk__lt=photo.pk)
            ).count()
        elif kind == "review":
            animal_id = photo.submission.animal_id
            index = photos.filter(
                Q(submission__animal_id__lt=animal_id)
                | Q(submission__animal_id=animal_id, pk__gt=photo.pk)
            ).count()
        else:
            index = photos.filter(pk__lt=photo.pk).count()
    else:
        try:
            index = int(request.GET.get("index", 0))
        except (ValueError, TypeError):
            return JsonResponse({"error": "Invalid photo position."}, status=400)
        index = index % total if total else 0
        photo = next(iter(photos[index : index + 1]), None) if total else None
        if total and photo is None:
            return JsonResponse(
                {"error": "Image no longer available.", "total": photos.count()},
                status=404,
            )
    return JsonResponse(
        {
            "id": photo.pk if photo else None,
            "index": index,
            "total": total,
            "src": photo.url if photo else "",
            "caption": (photo.original_filename or f"Photo {index + 1}")
            if photo
            else "No images available",
        }
    )
