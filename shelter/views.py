import asyncio
import hmac
import json
from datetime import date
from decimal import Decimal
from functools import wraps
from pathlib import Path
from uuid import UUID, uuid4

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q, Sum, Max, Value, DecimalField, F, Count, Prefetch, Window
from django.db.models.functions import Coalesce, Lower, RowNumber
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    JsonResponse,
    StreamingHttpResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from .edit_leases import active_lease, editor_context, lock_lost_response
from .forms import (
    AccountForm,
    AnimalForm,
    OrganizationForm,
    SubmissionForm,
    UserManageForm,
    VolunteerHourForm,
    SetupAccessForm,
    SetupModeForm,
    FirstAdminForm,
    SetupOrganizationForm,
)
from .measurements import preferred_units
from .branding import favicon_urls
from .branding_images import (
    branding_preview_bytes,
)
from .branding_uploads import (
    KINDS as BRANDING_KINDS,
    start_session,
    discard_session,
    stage_upload,
    save_branding_form,
)
from .diagnostics import system_snapshot
from .gallery import BANK_LIMIT, save_selection
from .transfers import (
    request_files as staged_request_files,
    consume as consume_transfer,
)
from .models import (
    Animal,
    AnimalPhoto,
    Organization,
    Installation,
    PendingBrandingUpload,
    PhotoUploadBatch,
    Submission,
    SubmissionPhoto,
    User,
    VolunteerHour,
)
from .images import PhotoDuplicates, delete_photo_files
from .installation import (
    authorized_setup,
    setup_code,
    complete_demo_setup,
    select_production_setup,
    create_first_admin,
    complete_production_setup,
)
from .listing import animal_results, animal_sort, staff_user, with_card_covers
from .history import record_change, snapshot
from .photo_batches import (
    cancel_photo_batch,
    create_photo_batch,
    screen_photo_uploads,
    existing_originals,
    duplicate_photo_message,
    SUGGESTION_FIELDS,
    finalize_photo_batch,
    parse_crop_payload,
)


def roles(*allowed):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapped(request, *args, **kwargs):
            if not request.user.is_superuser and request.user.role not in allowed:
                raise PermissionDenied
            return fn(request, *args, **kwargs)

        return wrapped

    return decorator


def _featured_animals():
    eligible = Animal.objects.filter(status="Available", is_archived=False)
    ids = list(eligible.order_by(Lower("name"), "pk").values_list("pk", flat=True))
    limit = 3
    if len(ids) > limit:
        today = timezone.localdate(timezone=timezone.get_default_timezone())
        days_since_epoch = (today - date(1970, 1, 1)).days
        start = (days_since_epoch * limit) % len(ids)
        end = start + limit
        ids = ids[start:end] + ids[: max(0, end - len(ids))]
    animals_by_id = with_card_covers(eligible).in_bulk(ids)
    return [animals_by_id[pk] for pk in ids if pk in animals_by_id]


def home(request):
    return render(request, "home.html", {"animals": _featured_animals()})


def healthz(request):
    return JsonResponse({"status": "ok", "version": settings.APP_VERSION})


@never_cache
def setup_instance(request):
    installation = Installation.current()
    if installation.is_complete:
        return redirect("home")
    if installation.first_admin_id:
        if not request.user.is_authenticated:
            return redirect(f"{reverse('login')}?next={reverse('setup')}")
        if (
            request.user.pk != installation.first_admin_id
            or request.user.role != User.Role.ADMIN
        ):
            raise PermissionDenied
        step, form_type = "organization", SetupOrganizationForm
    elif not authorized_setup(request, installation):
        step, form_type = "access", SetupAccessForm
    elif installation.mode == Installation.Mode.PRODUCTION:
        step, form_type = "admin", FirstAdminForm
    else:
        step, form_type = "mode", SetupModeForm
    form = form_type(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            if step == "access":
                if not hmac.compare_digest(
                    form.cleaned_data["code"], setup_code(installation)
                ):
                    form.add_error("code", "The setup access code is incorrect.")
                else:
                    request.session["setup_authorized"] = setup_code(installation)
                    return redirect("setup")
            elif step == "mode":
                if form.cleaned_data["mode"] == Installation.Mode.DEMO:
                    complete_demo_setup()
                    request.session.pop("setup_authorized", None)
                    messages.success(
                        request, "Demo instance ready. Use the example accounts below."
                    )
                    return redirect("login")
                select_production_setup()
                return redirect("setup")
            elif step == "admin":
                user = create_first_admin(form)
                login(request, user)
                return redirect("setup")
            else:
                complete_production_setup(request.user, form.cleaned_data["name"])
                request.session.pop("setup_authorized", None)
                messages.success(
                    request,
                    "Your instance is ready. Add your first animal or customize the organization branding.",
                )
                return redirect("animals")
        except ValidationError as exc:
            form.add_error(None, exc)
    return render(request, "setup.html", {"form": form, "setup_step": step})


def media_file(request, path):
    # Authorize the exact storage key; never let static.serve normalize a path
    # from a public directory into private originals after our checks.
    if (
        path.startswith("/")
        or "\\" in path
        or any(part in {".", ".."} for part in path.split("/"))
    ):
        raise Http404
    if path.startswith("private-originals/"):
        raise Http404
    if not path.startswith("branding/"):
        visible = AnimalPhoto.objects.filter(image=path)
        if not staff_user(request.user):
            visible = visible.filter(is_published=True)
            if not request.user.is_authenticated:
                visible = visible.filter(animal__status="Available", animal__is_archived=False)
        contributed = SubmissionPhoto.objects.filter(image=path)
        if not staff_user(request.user):
            contributed = (
                contributed.filter(submission__user=request.user)
                if request.user.is_authenticated
                else contributed.none()
            )
        if not visible.exists() and not contributed.exists():
            raise Http404
    from django.views.static import serve

    return serve(request, path, document_root=settings.MEDIA_ROOT)


@roles("Administrator", "Employee")
def original_photo(request, kind, pk):
    if kind == "animal":
        photo = get_object_or_404(AnimalPhoto, pk=pk)
    elif kind == "submission":
        photo = get_object_or_404(SubmissionPhoto, pk=pk)
    else:
        raise Http404
    if not photo.original_image:
        raise Http404
    filename = photo.original_filename or Path(photo.original_image.name).name
    try:
        response = FileResponse(
            photo.original_image.open("rb"), as_attachment=True, filename=filename
        )
    except OSError:
        raise Http404
    return response


def sign_in(request):
    if request.user.is_authenticated:
        return redirect("animals")
    if request.method == "POST":
        email = request.POST.get("email", "").lower().strip()
        user = authenticate(
            request, username=email, password=request.POST.get("password", "")
        )
        if user and user.is_active:
            login(request, user)
            names = user.full_name.split()
            greeting = f"Welcome back, {names[0]}!" if names else "Welcome back!"
            messages.success(request, greeting)
            destination = request.GET.get("next", "")
            return redirect(
                destination
                if url_has_allowed_host_and_scheme(
                    destination,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                )
                else "animals"
            )
        messages.error(
            request, "Email or password is incorrect, or the account is inactive."
        )
    return render(request, "login.html")


@require_POST
def sign_out(request):
    logout(request)
    messages.success(request, "You have been signed out.")
    return redirect("login")


def animals(request):
    qs, form = animal_results(request.GET, request.user)
    page = Paginator(with_card_covers(qs), 12).get_page(request.GET.get("page"))
    sort = animal_sort(request.GET)
    sort_filters = [
        (name, request.GET[name])
        for name in (*form.fields, "view")
        if name in request.GET
    ]
    sort_key, sort_suffix = sort.split("_")
    direction = "ascending" if sort_suffix == "asc" else "descending"
    return render(
        request,
        "animals.html",
        {
            "animals": page.object_list,
            "page_obj": page,
            "filter_form": form,
            "public": not request.user.is_authenticated,
            "can_edit_animals": staff_user(request.user),
            "sort": sort,
            "sort_filters": sort_filters,
            "sort_columns": {
                key: {
                    "key": key,
                    "label": label,
                    "next_sort": f"{key}_desc" if sort == f"{key}_asc" else f"{key}_asc",
                    "direction": direction if sort_key == key else None,
                }
                for key, label in (("name", "Name"), ("id", "Animal ID"), ("age", "Age"))
            },
            "result_view": "rows" if request.GET.get("view") == "rows" else "cards",
        },
    )


@require_GET
@never_cache
def animal_search_options(request):
    field = request.GET.get("field", "q")
    if field not in {"q", "breed"}:
        raise Http404
    params = request.GET.copy()
    query = params.get("q", "").strip()[:160]
    params.pop("q", None)
    params[field] = query
    animals, _ = animal_results(params, request.user)
    if field == "breed":
        choices = (
            animals.exclude(breed="")
            .order_by("breed")
            .values_list("breed", flat=True)
            .distinct()
        )
        return search_options_page(
            request, choices, lambda breed: {"name": breed, "value": breed}
        )
    return search_options_page(
        request,
        animals.values("name", "animal_id"),
        lambda animal: {**animal, "value": animal["animal_id"]},
    )


def animal_profile(request, pk):
    animal = get_object_or_404(Animal, pk=pk)
    if not request.user.is_authenticated and (animal.is_archived or animal.status != "Available"):
        raise Http404
    qs, _ = animal_results(request.GET, request.user)
    ids = list(qs.values_list("pk", flat=True))
    position = ids.index(animal.pk) if animal.pk in ids else None
    return render(
        request,
        "animal_profile.html",
        {
            "animal": animal,
            "staff_view": staff_user(request.user),
            "profile_photos": list(animal.published_photos),
            "result_position": position + 1 if position is not None else None,
            "result_total": len(ids),
            "previous_animal": ids[position - 1]
            if position is not None and position > 0
            else None,
            "next_animal": ids[position + 1]
            if position is not None and position + 1 < len(ids)
            else None,
        },
    )


@roles("Administrator", "Employee")
@require_GET
def animal_history(request, pk):
    animal = get_object_or_404(Animal, pk=pk)
    entries = animal.changes.select_related("actor")
    return render(
        request,
        "animal_history.html",
        {
            "animal": animal,
            "page_obj": Paginator(entries, 10).get_page(request.GET.get("page")),
        },
    )


def preflight_duplicate_count(request):
    # This is UI feedback only. Server checks always verify the bytes received.
    value = request.POST.get("photo_duplicates_skipped", "")
    if len(value) <= 2 and value.isascii() and value.isdigit():
        return min(int(value), 20)
    return 0


def photo_form_redirect(request, destination):
    if request.headers.get("X-Photo-Form") == "1":
        return JsonResponse({"redirect_url": destination})
    return redirect(destination)


@roles("Administrator", "Employee")
@never_cache
@transaction.atomic
def animal_edit(request, pk=None, suggestion_id=None):
    animals = Animal.objects.select_for_update() if request.method == "POST" else Animal.objects
    animal = get_object_or_404(animals, pk=pk) if pk else None
    lease = active_lease(request, animal) if animal and request.method == "POST" else None
    lock_lost = bool(animal and request.method == "POST" and not lease)
    lock_context = editor_context(request, animal, lease)
    suggestion = None
    if suggestion_id is not None:
        suggestion = get_object_or_404(
            Submission.objects.select_related("user"), pk=suggestion_id, animal=animal
        )
        if not suggestion.written_suggestions:
            raise Http404
    before = {}
    transfer = None
    transfer_error = None
    skipped = preflight_duplicate_count(request) if request.method == "POST" else 0
    editor_url = reverse("animal_edit", args=[pk]) if pk else reverse("animal_new")
    if suggestion:
        editor_url = reverse("animal_edit_suggestion", args=[animal.pk, suggestion.pk])
    if request.method == "POST":
        try:
            # A completed receipt can be replayed after a successful save releases
            # its edit lease. Unfinished transfers still require the active lease.
            source_files, transfer = staged_request_files(request, allow_unfinished=not lock_lost)
            if transfer and transfer.state == "consumed":
                return photo_form_redirect(request, transfer.result["response"]["redirect_url"])
        except ValidationError as exc:
            source_files = request.FILES
            transfer_error = exc
        if lock_lost and request.headers.get("X-Photo-Form") == "1":
            return lock_lost_response()
        form = AnimalForm(
            request.POST,
            source_files,
            instance=animal,
            user=request.user,
            measurement_units=preferred_units(request),
        )
        if transfer_error:
            form.add_error("photos", transfer_error)
        remove_ids = {
            parse_positive_pk(value) for value in request.POST.getlist("remove_photo")
        }
        publish_ids = {
            parse_positive_pk(value) for value in request.POST.getlist("publish_photo")
        }
        primary_photo_id = request.POST.get("primary_photo", "")
        requested_cover = parse_positive_pk(primary_photo_id)
        if (
            None in remove_ids
            or None in publish_ids
            or (primary_photo_id and requested_cover is None)
        ):
            form.add_error(
                "photos", "A photo selection is invalid. Check the photo bank and try again."
            )
            remove_ids.discard(None)
            publish_ids.discard(None)
        if not lock_lost and form.is_valid():
            try:
                with transaction.atomic():
                    if suggestion:
                        suggestion = get_object_or_404(Submission.objects.select_for_update(), pk=suggestion.pk)
                        if suggestion.status != "Pending":
                            raise ValidationError("The suggestion is no longer pending.", code="suggestion_reviewed")
                    if animal:
                        # Recheck under lock after validation to reject stale editor saves.
                        locked = Animal.objects.get(pk=animal.pk)
                        before = snapshot(locked)
                        if (
                            locked.status == "Deceased"
                            and form.cleaned_data.get("status") != "Deceased"
                        ):
                            raise ValidationError(
                                "This animal was confirmed deceased while you were editing. Reload the record."
                            )
                    uploads, duplicates = screen_photo_uploads(
                        form.cleaned_data["photos"], animal, exclude_bank=remove_ids,
                    )
                    duplicates += skipped
                    if (animal.photos.exclude(id__in=remove_ids).count() if animal else 0) + len(uploads) > BANK_LIMIT:
                        raise ValidationError(f"An animal photo bank can contain no more than {BANK_LIMIT} photos.")
                    obj = form.save(commit=False)
                    published = set(locked.photos.filter(is_published=True).values_list("pk", flat=True)) if animal else set()
                    cover = locked.primary_photo if animal else None
                    if (
                        animal and not suggestion and duplicates and not uploads and not remove_ids
                        and publish_ids == published and requested_cover in (None, cover.pk if cover else None)
                        and all(getattr(obj, field) == getattr(locked, field) for field in before)
                    ):
                        consume_transfer(transfer, request, {"redirect_url": editor_url})
                        lease.delete()
                        messages.info(request, duplicate_photo_message(duplicates) + " No changes were saved.")
                        return photo_form_redirect(request, editor_url)
                    confirming_deceased = (
                        obj.status == "Deceased" and not form.was_deceased
                    )
                    if confirming_deceased:
                        obj.deceased_at = timezone.now()
                        obj.deceased_by = request.user
                        obj.deceased_reason = form.cleaned_data[
                            "deceased_reason"
                        ].strip()
                    if not obj.animal_id:
                        # New profiles have no row to lock yet. Serialize allocation
                        # on the singleton that already exists after instance setup.
                        Installation.objects.select_for_update().get(pk=1)
                        number = 1001
                        while Animal.objects.filter(animal_id=f"TT-{number}").exists():
                            number += 1
                        obj.animal_id = f"TT-{number}"
                    obj.save()
                    record_change(
                        obj,
                        request.user,
                        before=before,
                        action="Profile updated" if pk else "Profile created",
                    )
                    form.save_m2m()
                    previous_gallery = list(
                        obj.photos.values_list("pk", "is_published")
                    )
                    save_selection(
                        obj,
                        remove_ids=remove_ids,
                        publish_ids=publish_ids,
                        primary_id=requested_cover,
                    )
                    after_gallery = list(obj.photos.values_list("pk", "is_published"))
                    if previous_gallery != after_gallery:
                        record_change(
                            obj,
                            request.user,
                            action="Photo bank updated",
                            details=[
                                {
                                    "field": "Published photo IDs",
                                    "before": ", ".join(
                                        str(i)
                                        for i, public in previous_gallery
                                        if public
                                    ),
                                    "after": ", ".join(
                                        str(i) for i, public in after_gallery if public
                                    ),
                                },
                                {
                                    "field": "Deleted photos",
                                    "before": "",
                                    "after": str(len(remove_ids)),
                                },
                            ],
                        )
                    batch = (
                        create_photo_batch(
                            user=request.user,
                            animal=obj,
                            workflow=PhotoUploadBatch.Workflow.STAFF,
                            uploads=uploads,
                            form_data={},
                        )
                        if uploads
                        else None
                    )
                    if suggestion:
                        suggestion.status = "Accepted"
                        suggestion.reviewed_by = request.user
                        suggestion.reviewed_at = timezone.now()
                        suggestion.save(update_fields=["status", "reviewed_by", "reviewed_at"])
                if suggestion:
                    messages.success(request, "The suggestion was accepted and moved out of the review queue.")
                if duplicates:
                    messages.info(request, duplicate_photo_message(duplicates))
                destination = reverse("photo_batch_crop", args=[batch.pk]) if batch else reverse("animal_profile", args=[obj.pk])
                consume_transfer(transfer, request, {"redirect_url": destination})
                if lease:
                    lease.delete()
                if batch:
                    messages.success(
                        request,
                        f"{obj.name}’s profile is saved. Crop the uploaded photos next. Canceling discards only these uploads, not the saved profile.",
                    )
                    return photo_form_redirect(request, destination)
                messages.success(request, f"Animal profile {obj.animal_id} was saved.")
                return photo_form_redirect(request, destination)
            except ValidationError as exc:
                if suggestion and getattr(exc, "code", None) == "suggestion_reviewed":
                    form.add_error(None, "This suggestion has already been reviewed. Open the profile editor separately to make further changes.")
                else:
                    form.add_error("photos", " ".join(exc.messages))
    else:
        form = AnimalForm(
            instance=animal,
            user=request.user,
            measurement_units=preferred_units(request),
        )
    selected_primary_id = (
        request.POST.get("primary_photo", "")
        if request.method == "POST"
        else str(animal.primary_photo.pk)
        if animal and animal.primary_photo
        else ""
    )
    resumable = (
        PhotoUploadBatch.objects.filter(
            user=request.user,
            animal=animal,
            workflow=PhotoUploadBatch.Workflow.STAFF,
            status=PhotoUploadBatch.Status.PENDING,
            expires_at__gt=timezone.now(),
        ).first()
        if animal
        else None
    )
    return render(
        request,
        "animal_form.html",
        {
            **lock_context,
            "form": form,
            "animal": animal,
            "suggestion": suggestion,
            "editor_url": editor_url,
            "photo_duplicates_skipped": skipped,
            "max_photo_bytes": settings.MAX_PHOTO_SIZE_MB * 1024 * 1024,
            "selected_primary_id": selected_primary_id,
            "selected_public_ids": publish_ids
            if request.method == "POST"
            else set(
                animal.photos.filter(is_published=True).values_list("pk", flat=True)
            )
            if animal
            else set(),
            "resumable_batch": resumable,
            "transfer_unavailable": transfer_error is not None,
        },
        status=409 if lock_lost else 200,
    )


@roles("Volunteer")
@transaction.atomic
def submit_update(request, pk):
    animal = get_object_or_404(Animal, pk=pk, is_archived=False)
    transfer = None
    transfer_error = None
    skipped = preflight_duplicate_count(request) if request.method == "POST" else 0
    if request.method == "POST":
        try:
            source_files, transfer = staged_request_files(request)
            if transfer and transfer.state == "consumed":
                return photo_form_redirect(request, transfer.result["response"]["redirect_url"])
        except ValidationError as exc:
            source_files = request.FILES
            transfer_error = exc
        form = SubmissionForm(request.POST, source_files, duplicates_omitted=bool(skipped))
        if transfer_error:
            form.add_error("photos", transfer_error)
        if form.is_valid():
            try:
                animal = get_object_or_404(Animal.objects.select_for_update(), pk=pk, is_archived=False)
                uploads, duplicates = screen_photo_uploads(
                    form.cleaned_data["photos"], animal, contributor=request.user,
                )
                data = {key: form.cleaned_data.get(key, "") for key in SUGGESTION_FIELDS}
                duplicates += skipped
                if duplicates:
                    messages.info(request, duplicate_photo_message(duplicates))
                if uploads:
                    batch = create_photo_batch(
                        user=request.user,
                        animal=animal,
                        workflow=PhotoUploadBatch.Workflow.VOLUNTEER,
                        uploads=uploads,
                        form_data=data,
                    )
                    destination = reverse("photo_batch_crop", args=[batch.pk])
                    consume_transfer(transfer, request, {"redirect_url": destination})
                    messages.success(request, "Your photos have uploaded. Crop each one before submitting your update.")
                    return photo_form_redirect(request, destination)
                if not any(data.values()):
                    destination = reverse("submit_update", args=[animal.pk])
                    consume_transfer(transfer, request, {"redirect_url": destination})
                    messages.info(request, "No update was submitted.")
                    return photo_form_redirect(request, destination)
                Submission.objects.create(animal=animal, user=request.user, **data)
                destination = reverse("submissions")
                consume_transfer(transfer, request, {"redirect_url": destination})
                messages.success(request, "Your update was submitted for staff review.")
                return photo_form_redirect(request, destination)
            except ValidationError as exc:
                form.add_error("photos", " ".join(exc.messages))
    else:
        draft = request.session.get("volunteer_submission_draft", {})
        initial = None
        if draft.get("user") == request.user.pk and draft.get("animal") == animal.pk:
            initial = request.session.pop("volunteer_submission_draft")["data"]
            initial = dict(initial)
            for name in ("temperament", "good_with"):
                initial[name] = [
                    value.strip()
                    for value in initial.get(name, "").split(",")
                    if value.strip()
                ]
        form = SubmissionForm(initial=initial)
    resumable = PhotoUploadBatch.objects.filter(
        user=request.user,
        animal=animal,
        workflow=PhotoUploadBatch.Workflow.VOLUNTEER,
        status=PhotoUploadBatch.Status.PENDING,
        expires_at__gt=timezone.now(),
    ).first()
    return render(
        request,
        "submit.html",
        {
            "animal": animal,
            "form": form,
            "resumable_batch": resumable,
            "transfer_unavailable": transfer_error is not None,
            "photo_duplicates_skipped": skipped,
            "max_photo_bytes": settings.MAX_PHOTO_SIZE_MB * 1024 * 1024,
        },
    )


@login_required
def photo_batch_crop(request, batch_id):
    batch = get_object_or_404(
        PhotoUploadBatch.objects.select_related("animal", "user").prefetch_related(
            "photos"
        ),
        pk=batch_id,
        user=request.user,
    )
    staff_batch = batch.workflow == PhotoUploadBatch.Workflow.STAFF
    if staff_batch:
        if not staff_user(request.user):
            raise PermissionDenied
        if request.POST.get("after_save") == "photo_bank":
            destination = reverse("animal_edit", args=[batch.animal_id]) + "#photo-bank"
        else:
            destination = reverse("animal_profile", args=[batch.animal_id])
    else:
        destination = reverse("submissions")
    if batch.status == PhotoUploadBatch.Status.COMPLETED:
        messages.info(request, "These photos have already been saved.")
        return redirect(destination)
    crop_payload = {}
    if request.method == "POST":
        if timezone.now() >= batch.expires_at:
            messages.error(request, "The time to crop these photos has expired. Cancel this session and select the photos again.")
        else:
            try:
                crop_payload = parse_crop_payload(request.POST, batch.photos.all())
                result_kind, result_id, duplicates = finalize_photo_batch(
                    batch.pk, request.user, crop_payload
                )
                if duplicates:
                    messages.info(request, duplicate_photo_message(duplicates))
                if result_kind == "duplicate_staff":
                    messages.info(request, "No new photos were saved.")
                elif result_id is None:
                    messages.info(request, "No update was submitted.")
                    return redirect("submit_update", pk=batch.animal_id)
                else:
                    messages.success(request, "Your changes were saved." if duplicates else "All photo crops were saved.")
                return redirect(destination)
            except (PhotoUploadBatch.DoesNotExist, Animal.DoesNotExist) as exc:
                raise Http404 from exc
            except (ValidationError, OSError) as exc:
                try:
                    batch.refresh_from_db()
                except PhotoUploadBatch.DoesNotExist as missing:
                    raise Http404 from missing
                if batch.status == PhotoUploadBatch.Status.COMPLETED:
                    messages.info(request, "These photos have already been saved.")
                    return redirect(destination)
                messages.error(
                    request,
                    " ".join(exc.messages)
                    if isinstance(exc, ValidationError)
                    else "We couldn’t finish processing the photos. Your uploads are still available. Try saving the crops again or discard the uploads.",
                )
    crop_cards = []
    for photo in batch.photos.all():
        values = crop_payload.get(str(photo.pk), {})
        crop_cards.append({
            "photo": photo,
            "orientation": values.get("orientation", ""),
            "crop": json.dumps(values.get("crop", {})),
        })
    return render(
        request,
        "photo_batch_crop.html",
        {
            "batch": batch,
            "crop_cards": crop_cards,
            "server_now": timezone.now().isoformat(),
            "landscape_ratio": max(settings.PHOTO_WEB_SIZE)
            / min(settings.PHOTO_WEB_SIZE),
        },
    )


@never_cache
@login_required
@require_GET
def photo_batch_preview(request, batch_id, photo_id):
    batch = get_object_or_404(
        PhotoUploadBatch,
        pk=batch_id,
        user=request.user,
        status=PhotoUploadBatch.Status.PENDING,
        expires_at__gt=timezone.now(),
    )
    if batch.workflow == PhotoUploadBatch.Workflow.STAFF and not staff_user(request.user):
        raise PermissionDenied
    photo = get_object_or_404(batch.photos, pk=photo_id)
    try:
        with photo.original.open("rb") as original:
            preview = branding_preview_bytes(original.read())
    except (OSError, ValidationError, ValueError) as exc:
        raise Http404 from exc
    return HttpResponse(preview, content_type="image/jpeg")


@require_POST
@login_required
def photo_batch_cancel(request, batch_id):
    batch = get_object_or_404(PhotoUploadBatch, pk=batch_id, user=request.user)
    animal_id = batch.animal_id
    workflow = batch.workflow
    try:
        canceled = cancel_photo_batch(batch)
    except PhotoUploadBatch.DoesNotExist as exc:
        raise Http404 from exc
    if not canceled:
        messages.info(
            request,
            "This photo upload has already finished. No saved photos were discarded.",
        )
        return (
            redirect("animal_profile", pk=animal_id)
            if workflow == PhotoUploadBatch.Workflow.STAFF
            else redirect("submissions")
        )
    if workflow == PhotoUploadBatch.Workflow.VOLUNTEER:
        request.session["volunteer_submission_draft"] = {
            "user": request.user.pk,
            "animal": animal_id,
            "data": {
                name: batch.submission_data.get(name, "")
                for name in (
                    "observations",
                    "temperament",
                    "good_with",
                    "energy_level",
                    "notes",
                )
            },
        }
    messages.success(
        request,
        "Only the uploaded photos were discarded. The saved animal profile and its existing photos were kept."
        if workflow == PhotoUploadBatch.Workflow.STAFF
        else "Only the uploaded photos were discarded. Your written update is back in the form and has not been submitted.",
    )
    return (
        redirect("animal_edit", pk=animal_id)
        if workflow == PhotoUploadBatch.Workflow.STAFF
        else redirect("submit_update", pk=animal_id)
    )


def submission_animal_options():
    return (
        Animal.objects.filter(submissions__isnull=False)
        .distinct()
        .order_by(Lower("name"), "pk")
    )


@require_GET
@roles("Administrator", "Employee")
@never_cache
def submission_animal_search(request):
    query = request.GET.get("q", "").strip()[:160]
    choices = submission_animal_options()
    if query:
        choices = choices.filter(
            Q(name__icontains=query) | Q(animal_id__icontains=query)
        )
    return search_options_page(
        request,
        choices,
        lambda a: {
            "id": str(a.pk),
            "name": a.name,
            "animal_id": a.animal_id,
            "label": f"{a.name} · {a.animal_id}",
        },
        size=20,
    )


def search_options_page(request, choices, serialize, size=8):
    page = Paginator(choices, size).get_page(request.GET.get("page"))
    return JsonResponse(
        {
            "results": [serialize(item) for item in page.object_list],
            "count": page.paginator.count,
            "page": page.number,
            "has_previous": page.has_previous(),
            "has_next": page.has_next(),
            "start": page.start_index(),
            "end": page.end_index(),
        }
    )


def photo_review_page(request, photos):
    detail_id = request.GET.get("photo_animal", "")
    if detail_id:
        if not detail_id.isascii() or not detail_id.isdecimal() or len(detail_id) > 19:
            raise Http404
        detail_id = int(detail_id)
        if not 0 < detail_id <= 2**63 - 1:
            raise Http404
        animal = get_object_or_404(Animal, pk=detail_id)
        page = Paginator(photos.filter(submission__animal=animal), 12).get_page(
            request.GET.get("page")
        )
        groups = [
            {"animal": animal, "photos": page.object_list, "count": page.paginator.count}
        ]
        return page, groups if page.object_list else [], animal

    grouped_counts = (
        photos.values("submission__animal_id")
        .annotate(count=Count("pk"))
        .order_by("submission__animal_id")
    )
    page = Paginator(grouped_counts, 6).get_page(request.GET.get("page"))
    group_counts = {row["submission__animal_id"]: row["count"] for row in page}
    previews = (
        photos.filter(submission__animal_id__in=group_counts)
        .annotate(
            preview_position=Window(
                expression=RowNumber(),
                partition_by=F("submission__animal_id"),
                order_by=F("pk").desc(),
            )
        )
        .filter(preview_position__lte=3)
    )
    groups = {}
    for photo in previews:
        animal = photo.submission.animal
        group = groups.setdefault(
            animal.pk,
            {
                "animal": animal,
                "photos": [],
                "count": group_counts[animal.pk],
                "preview_only": group_counts[animal.pk] > 3,
            },
        )
        group["photos"].append(photo)
    return page, list(groups.values()), None


@roles("Administrator", "Employee", "Volunteer")
def submissions(request):
    volunteer_view = request.user.role == "Volunteer" and not request.user.is_superuser
    kind = "contributions" if volunteer_view else request.GET.get("kind", "suggestions")
    if kind not in {"contributions", "suggestions", "photos"}:
        kind = "suggestions"
    base = Submission.objects.select_related("animal", "user", "reviewed_by")
    selected_animal = None
    animal_query = request.GET.get("animal_query", "").strip()[:160]
    if volunteer_view:
        base = base.filter(user=request.user)
    else:
        animal_id = request.GET.get("animal", "")
        if animal_id:
            try:
                animal_id = int(animal_id)
                if not 0 < animal_id <= 2**63 - 1:
                    raise ValueError
            except (ValueError, TypeError):
                base = base.none()
            else:
                selected_animal = Animal.objects.filter(pk=animal_id).first()
                base = base.filter(animal_id=animal_id)
        elif animal_query:
            base = base.filter(
                Q(animal__name__icontains=animal_query)
                | Q(animal__animal_id__icontains=animal_query)
            )
    counts, status = {}, ""
    if kind == "photos":
        data = (
            SubmissionPhoto.objects.filter(submission__in=base)
            .order_by("-pk")
            .select_related("submission__animal", "submission__user", "reviewed_by")
        )
        statuses = ("Pending", "Approved", "Rejected")
    else:
        data = base
        if not volunteer_view:
            data = data.exclude(
                observations="", temperament="", good_with="", energy_level="", notes=""
            )
        statuses = ("Pending", "Accepted", "Rejected")
    if not volunteer_view:
        status = request.GET.get("status", "Pending")
        if status not in statuses:
            status = "Pending"
        counts = {value: data.filter(status=value).count() for value in statuses}
        data = data.filter(status=status)
        if kind == "photos":
            data = data.order_by("submission__animal_id", "-pk")
    else:
        data = data.annotate(photo_count=Count("photos")).order_by("-created_at", "-pk")
        data = data.prefetch_related(
            Prefetch(
                "photos",
                queryset=SubmissionPhoto.objects.order_by("pk")[:3],
                to_attr="preview_photos",
            )
        )
    if kind == "photos":
        page, photo_groups, photo_animal = photo_review_page(request, data)
    else:
        page = Paginator(data, 10).get_page(request.GET.get("page"))
        photo_groups, photo_animal = [], None
    return render(
        request,
        "submissions.html",
        {
            "submissions": page.object_list if kind != "photos" else [],
            "page_obj": page,
            "photo_groups": photo_groups,
            "photo_animal": photo_animal,
            "can_review_photos": status == "Pending" and any(
                not group.get("preview_only") for group in photo_groups
            ),
            "status": status,
            "kind": kind,
            "counts": counts,
            "volunteer_view": volunteer_view,
            "selected_animal": selected_animal,
            "animal_query": f"{selected_animal.name} · {selected_animal.animal_id}"
            if selected_animal
            else animal_query,
            "animal_filter_id": request.GET.get("animal", "")
            if not volunteer_view
            else "",
        },
    )


@roles("Administrator", "Employee", "Volunteer")
def contribution_detail(request, pk):
    contribution = get_object_or_404(
        Submission.objects.select_related("animal", "user"), pk=pk
    )
    volunteer_view = not staff_user(request.user)
    if volunteer_view and contribution.user_id != request.user.pk:
        raise Http404
    return render(
        request,
        "contribution_detail.html",
        {
            "contribution": contribution,
            "volunteer_view": volunteer_view,
            "page_obj": Paginator(contribution.photos.order_by("pk"), 10).get_page(
                request.GET.get("page")
            ),
        },
    )


@require_POST
@roles("Administrator", "Employee")
def reject_submission(request, pk):
    with transaction.atomic():
        submission = get_object_or_404(
            Submission.objects.select_for_update(), pk=pk, status="Pending"
        )
        if not submission.written_suggestions:
            raise Http404
        submission.status = "Rejected"
        submission.rejection_reason = request.POST.get("reason", "").strip()[:1000]
        submission.reviewed_by = request.user
        submission.reviewed_at = timezone.now()
        submission.save(
            update_fields=["status", "rejection_reason", "reviewed_by", "reviewed_at"]
        )
    messages.success(request, "The suggestion was rejected.")
    return redirect(reverse("submissions") + "?kind=suggestions&status=Rejected")


@require_POST
@roles("Administrator", "Employee")
def review_photos(request):
    action = request.POST.get("action")
    if action not in {"approve", "reject"}:
        raise Http404
    submissions_path = reverse("submissions")
    queue_url = request.POST.get("return_to", "")
    if not queue_url.startswith(submissions_path + "?") or not url_has_allowed_host_and_scheme(
        queue_url, allowed_hosts=None, require_https=request.is_secure()
    ):
        queue_url = submissions_path + "?kind=photos"
    ids = {parse_positive_pk(value) for value in request.POST.getlist("photo")}
    if not ids or len(ids) > 20 or None in ids:
        messages.error(request, "Select between one and 20 pending photos.")
        return redirect(queue_url)
    try:
        with transaction.atomic():
            # Lock animals in a consistent order before the candidate rows.
            animal_ids = sorted(
                set(
                    SubmissionPhoto.objects.filter(pk__in=ids).values_list(
                        "submission__animal_id", flat=True
                    )
                )
            )
            animals = {
                a.pk: a
                for a in Animal.objects.select_for_update()
                .filter(pk__in=animal_ids)
                .order_by("pk")
            }
            photos = list(
                SubmissionPhoto.objects.select_for_update()
                .filter(pk__in=ids)
                .select_related("submission")
            )
            if len(photos) != len(ids) or any(p.status != "Pending" for p in photos):
                raise ValidationError(
                    "Some selected photos have already been reviewed. Reload the queue."
                )
            if action == "approve":
                for animal_id, animal in animals.items():
                    if (
                        animal.photos.count()
                        + sum(p.submission.animal_id == animal_id for p in photos)
                        > BANK_LIMIT
                    ):
                        raise ValidationError(
                            f"{animal.name}'s bank would exceed {BANK_LIMIT} photos. Delete bank images or select fewer candidates."
                        )
                if any(not p.image or not p.original_image for p in photos):
                    raise ValidationError(
                        "A selected photo is no longer available. Reject it instead."
                    )
                bank_checks = {
                    pk: PhotoDuplicates(existing_originals(animal))
                    for pk, animal in animals.items()
                }
                for photo in photos:
                    try:
                        with photo.original_image.open("rb") as source:
                            duplicate = bank_checks[photo.submission.animal_id].already_seen(source)
                    except FileNotFoundError as exc:
                        raise ValidationError("A selected photo is no longer available. Reject it instead.") from exc
                    if duplicate:
                        raise ValidationError(
                            f"{photo.original_filename} matches a photo already in the bank "
                            "or another selected photo. Unselect the duplicate before approving."
                        )
            for photo in photos:
                animal = animals[photo.submission.animal_id]
                if action == "approve":
                    AnimalPhoto.objects.create(
                        animal=animal,
                        source_photo=photo,
                        image=photo.image.name,
                        original_image=photo.original_image.name,
                        original_filename=photo.original_filename,
                        position=animal.photos.count(),
                    )
                else:
                    delete_photo_files(photo)
                photo.status = "Approved" if action == "approve" else "Rejected"
                photo.reviewed_by = request.user
                photo.reviewed_at = timezone.now()
                photo.rejection_reason = (
                    request.POST.get("reason", "").strip()[:1000]
                    if action == "reject"
                    else ""
                )
                photo.save(
                    update_fields=[
                        "status",
                        "reviewed_by",
                        "reviewed_at",
                        "rejection_reason",
                    ]
                )
            if action == "approve":
                for animal_id, animal in animals.items():
                    record_change(
                        animal,
                        request.user,
                        action="Contributed photos added to bank",
                        details=[
                            {
                                "field": "Unpublished photos added",
                                "before": "",
                                "after": str(
                                    sum(
                                        p.submission.animal_id == animal_id
                                        for p in photos
                                    )
                                ),
                            }
                        ],
                    )
        messages.success(
            request,
            f"{len(photos)} photo(s) "
            + (
                "approved into the private bank. Select up to five in the animal editor to publish."
                if action == "approve"
                else "rejected. Image files were deleted."
            ),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect(queue_url)


def filter_volunteers(volunteers, query):
    q = query.strip()
    if not q:
        return volunteers
    pk = parse_positive_pk(q.upper().removeprefix("V-"))
    match = Q(full_name__icontains=q)
    if pk is not None:
        match |= Q(pk=pk)
    return volunteers.filter(match)


def parse_positive_pk(value):
    digits = value.lstrip("0")
    if not digits.isascii() or not digits.isdecimal() or len(digits) > 19:
        return None
    pk = int(digits)
    return pk if pk < 2**63 else None


@roles("Administrator", "Employee")
@require_GET
@never_cache
def volunteer_search_options(request):
    volunteers = filter_volunteers(
        User.objects.filter(role=User.Role.VOLUNTEER), request.GET.get("q", "")
    ).order_by(Lower("full_name"), "pk")
    return search_options_page(
        request,
        volunteers.only("full_name"),
        lambda user: {
            "name": user.full_name,
            "description": user.volunteer_id,
            "value": user.volunteer_id,
        },
    )


def activity_page(request, volunteer):
    return Paginator(volunteer.hour_entries.all(), 20).get_page(
        request.GET.get("activity_page")
    )


@login_required
@require_GET
def my_activities(request):
    if request.user.role != User.Role.VOLUNTEER:
        raise PermissionDenied
    return render(
        request,
        "my_activities.html",
        {"volunteer": request.user, "entries": activity_page(request, request.user)},
    )


@roles("Administrator", "Employee")
@require_http_methods(["GET", "HEAD", "POST"])
@transaction.atomic
def volunteer_hours(request):
    if request.method == "POST":
        if "hour_id" in request.POST:
            return HttpResponse("Existing activities cannot be edited.", status=400)
        selected_id = parse_positive_pk(request.POST.get("user_id", ""))
        if selected_id is None:
            return HttpResponse("Select a volunteer before saving an activity.", status=400)
    else:
        raw_id = request.GET.get("user_id", "")
        selected_id = parse_positive_pk(raw_id) if raw_id else None
        if raw_id and selected_id is None:
            raise Http404
    volunteers = (
        User.objects.filter(role="Volunteer")
        .annotate(
            last_activity=Max("hour_entries__activity_date"),
            recorded_total=Coalesce(
                Sum("hour_entries__hours"),
                Value(Decimal("0")),
                output_field=DecimalField(max_digits=12, decimal_places=2),
            ),
        )
        .annotate(hours_total=F("recorded_total") + F("manual_adjustment"))
    )
    volunteers = filter_volunteers(volunteers, request.GET.get("q", ""))
    sort = request.GET.get("sort", "name")
    orders = {
        "name": "full_name",
        "id": "pk",
        "hours": "hours_total",
        "last": "last_activity",
    }
    sort = normalize_table_sort(sort, orders)
    key = orders[sort.lstrip("-")]
    descending = sort.startswith("-")
    order = F(key).desc(nulls_last=True) if descending else F(key).asc(nulls_last=True)
    volunteers = volunteers.order_by(order, "pk")
    page = Paginator(volunteers, 20).get_page(request.GET.get("page"))
    if selected_id is None and page.object_list:
        selected_id = page.object_list[0].pk
    selected = (
        get_object_or_404(
            User.objects.select_for_update() if request.method == "POST" else User.objects,
            role=User.Role.VOLUNTEER,
            pk=selected_id,
        )
        if selected_id
        else None
    )
    if request.method == "POST" and selected:
        form = VolunteerHourForm(request.POST, instance=VolunteerHour(user=selected))
        if form.is_valid():
            form.save()
            messages.success(request, "The volunteer activity was saved.")
            query = request.GET.copy()
            query["user_id"] = selected.pk
            query.pop("activity_page", None)
            return redirect(f"{reverse('volunteer_hours')}?{query.urlencode()}#volunteer-hours-record")
    else:
        form = VolunteerHourForm()
    return render(
        request,
        "hours.html",
        {
            "volunteers": page.object_list,
            "page_obj": page,
            "sort": sort,
            "columns": sortable_columns(
                sort,
                [
                    ("name", "Volunteer"),
                    ("id", "Volunteer ID"),
                    ("hours", "Total Hours"),
                    ("last", "Last Activity"),
                ],
            ),
            "selected": selected,
            "entries": activity_page(request, selected) if selected else None,
            "form": form,
        },
    )


def normalize_table_sort(sort, orders):
    return sort if sort.lstrip("-") in orders and not sort.startswith("--") else "name"


def sortable_columns(sort, columns):
    active_key = sort.removeprefix("-")
    direction = "descending" if sort.startswith("-") else "ascending"
    return [
        {
            "label": label,
            "next_sort": f"-{key}" if sort == key else key,
            "direction": direction if active_key == key else None,
        }
        for key, label in columns
    ]


def filter_users(users, params):
    q = params.get("q", "").strip()
    if q:
        users = users.filter(Q(full_name__icontains=q) | Q(email__icontains=q))
    role = params.get("role", "")
    if role in User.Role.values:
        users = users.filter(role=role)
    status = params.get("status", "")
    if status in {"active", "inactive"}:
        users = users.filter(is_active=status == "active")
    return users


@roles("Administrator")
@require_GET
@never_cache
def user_search_options(request):
    params = request.GET.copy()
    params["q"] = params.get("q", "")[:254]
    users = filter_users(User.objects.all(), params).order_by(Lower("full_name"), "pk")
    return search_options_page(
        request,
        users.values("full_name", "email"),
        lambda user: {
            "name": user["full_name"],
            "description": user["email"],
            "value": user["email"],
        },
    )


def user_list_return_url(request):
    list_url = reverse("users")
    query = request.GET.urlencode()
    return f"{list_url}?{query}#user-results" if query else f"{list_url}#user-results"


@roles("Administrator")
@require_http_methods(["GET", "HEAD", "POST"])
@transaction.atomic
def user_editor(request, pk=None):
    users = User.objects.select_for_update() if request.method == "POST" else User.objects
    instance = get_object_or_404(users, pk=pk) if pk is not None else None
    form = UserManageForm(
        request.POST if request.method == "POST" else None, instance=instance
    )
    if instance == request.user:
        form.fields["is_active"].disabled = True
        form.fields["is_active"].help_text = "You cannot deactivate your own account."
    return_url = user_list_return_url(request)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.username = user.email.lower()
        if form.cleaned_data.get("password"):
            user.set_password(form.cleaned_data["password"])
        user.save()
        if (
            user.role == "Volunteer"
            and form.cleaned_data.get("total_volunteer_hours") is not None
        ):
            recorded = user.hour_entries.aggregate(total=Sum("hours"))["total"] or 0
            user.manual_adjustment = (
                form.cleaned_data["total_volunteer_hours"] - recorded
            )
            user.save(update_fields=["manual_adjustment"])
        messages.success(request, "The user account was saved.")
        return redirect(return_url)
    return render(
        request,
        "user_editor.html",
        {"form": form, "editing_user": instance, "return_url": return_url},
    )


@roles("Administrator")
@require_http_methods(["GET", "HEAD"])
def manage_users(request):
    users = User.objects.annotate(
        recorded_total=Coalesce(
            Sum("hour_entries__hours"),
            Value(Decimal("0")),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
    ).annotate(hours_total=F("recorded_total") + F("manual_adjustment"))
    users = filter_users(users, request.GET)
    sort = request.GET.get("sort", "name")
    orders = {
        "name": "full_name",
        "email": "email",
        "role": "role",
        "status": "is_active",
        "hours": "hours_total",
    }
    sort = normalize_table_sort(sort, orders)
    key = orders[sort.lstrip("-")]
    users = users.order_by(("-" if sort.startswith("-") else "") + key, "pk")
    page = Paginator(users, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "users.html",
        {
            "users": page.object_list,
            "page_obj": page,
            "sort": sort,
            "roles": User.Role.values,
            "columns": sortable_columns(
                sort,
                [
                    ("name", "Name"),
                    ("email", "Email"),
                    ("role", "Role"),
                    ("status", "Status"),
                    ("hours", "Volunteer hours"),
                ],
            ),
        },
    )


@roles("Administrator")
@require_http_methods(["GET", "HEAD", "POST"])
@transaction.atomic
def user_status(request, pk):
    users = User.objects.select_for_update() if request.method == "POST" else User.objects
    target = get_object_or_404(users, pk=pk)
    return_url = user_list_return_url(request)
    if request.method != "POST":
        return render(request, "user_status.html", {"target": target, "return_url": return_url})
    action = request.POST.get("action")
    if target == request.user:
        messages.error(request, "You cannot deactivate your own account.")
    elif request.POST.get("confirm") != "on" or action not in {"activate", "deactivate"}:
        messages.error(request, "Confirm the account status change before continuing.")
    else:
        desired_status = action == "activate"
        if target.is_active != desired_status:
            target.is_active = desired_status
            target.save(update_fields=["is_active"])
        messages.success(
            request,
            "The account is active." if desired_status else "The account is inactive.",
        )
    return redirect(return_url)


@roles("Administrator")
@require_GET
@never_cache
def branding_original(request, kind):
    if kind not in BRANDING_KINDS:
        raise Http404
    org = Organization.current()
    original = getattr(org, f"{kind}_original")
    if not original:
        raise Http404
    filename = getattr(org, f"{kind}_original_filename") or Path(original.name).name
    try:
        return FileResponse(
            original.open("rb"),
            as_attachment=True,
            filename=filename,
            content_type="application/octet-stream",
        )
    except OSError as exc:
        raise Http404 from exc


@roles("Administrator")
@never_cache
@transaction.atomic
def organization(request):
    org = Organization.current()
    lease = None
    lock_lost = False
    if request.method == "POST":
        org = Organization.objects.select_for_update().get(pk=org.pk)
        lease = active_lease(request, org)
        lock_lost = lease is None
        if lock_lost and request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return lock_lost_response()
    initial = None
    if request.method == "GET":
        draft = request.session.get("branding_field_draft", {})
        draft_id = request.GET.get("draft")
        if draft_id and draft.get("id") == draft_id and draft.get("user") == request.user.pk:
            initial = draft.get("values")
            request.session.pop("branding_field_draft", None)
    form = OrganizationForm(
        request.POST or None, request.FILES or None, instance=org, initial=initial
    )
    context = {
        **editor_context(request, org, lease),
        "edit_lease_inner_gates": True,
        "branding_originals": {
            kind: bool(original and original.storage.exists(original.name))
            for kind in BRANDING_KINDS
            for original in [getattr(org, f"{kind}_original")]
        },
        "form": form,
        "branding_banner_ratio": settings.BRANDING_BANNER_SIZE[0]
        / settings.BRANDING_BANNER_SIZE[1],
        "branding_max_size": settings.BRANDING_MAX_SIZE_MB,
        "branding_timeout_seconds": max(1, settings.PHOTO_BATCH_TTL_MINUTES) * 60,
        "preview_animals": _featured_animals(),
    }

    def invalid_response():
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse(
                {
                    "errors": form.errors.get_json_data(),
                    "field_labels": {
                        name: field.label for name, field in form.fields.items()
                    },
                },
                status=400,
            )
        return render(request, "organization.html", context, status=409 if lock_lost else 200)

    if lease and form.is_valid():
        try:
            org = save_branding_form(request, form)
        except ValidationError as exc:
            form.add_error(None, exc)
            return invalid_response()
        lease.delete()
        favicon_urls(org, force=True)
        destination = reverse("organization")
        messages.success(request, "Your organization settings were saved.")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"redirect_url": destination})
        return redirect(destination)
    if request.method == "POST":
        return invalid_response()
    return render(request, "organization.html", context)


@roles("Administrator")
@never_cache
@transaction.atomic
def branding_preview(request, kind):
    if kind not in BRANDING_KINDS:
        raise Http404
    if request.method == "POST":
        org = Organization.objects.select_for_update().get(pk=Organization.current().pk)
        lease = active_lease(request, org)
        if lease is None:
            return lock_lost_response()
        if request.POST.get("action") == "start":
            session = start_session(request)
            return JsonResponse(
                {
                    "remaining_seconds": max(
                        0, (session.expires_at - timezone.now()).total_seconds()
                    )
                }
            )
        if request.POST.get("action") == "discard":
            discard_session(request)
            request.session.pop("branding_field_draft", None)
            result = {"discarded": True}
            if request.POST.get("preserve_fields") == "1":
                draft_id = uuid4().hex
                request.session["branding_field_draft"] = {
                    "id": draft_id,
                    "user": request.user.pk,
                    "values": {
                        name: request.POST.get(name, "")[:limit]
                        for name, limit in (
                            ("name", 160),
                            ("primary_color", 7),
                            ("secondary_color", 7),
                        )
                    },
                }
                result["redirect_url"] = reverse("organization") + "?draft=" + draft_id
            lease.delete()
            return JsonResponse(result)
        try:
            files, transfer = staged_request_files(request, purpose=kind, field="image")
            if transfer and transfer.state == "consumed":
                return JsonResponse(transfer.result["response"])
            upload = files.get("image")
            if not upload:
                return JsonResponse(
                    {"error": "Choose an image to preview."}, status=400
                )
            pending = stage_upload(request, kind, upload)
            result = {
                "pending_token": str(pending.pk),
                "preview_url": reverse("branding_preview", args=[kind])
                + "?pending="
                + str(pending.pk),
            }
            consume_transfer(transfer, request, result)
            return JsonResponse(result)
        except ValidationError as exc:
            return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    elif request.method == "GET":
        if request.GET.get("pending"):
            try:
                token = UUID(request.GET["pending"])
            except (ValueError, TypeError):
                raise Http404
            pending = get_object_or_404(
                PendingBrandingUpload,
                pk=token,
                kind=kind,
                session__user=request.user,
                session__expires_at__gt=timezone.now(),
            )
            try:
                return FileResponse(
                    pending.preview.open("rb")
                )
            except OSError:
                raise Http404
        org = Organization.current()
        source = getattr(org, f"{kind}_original") or getattr(org, kind)
        if not source:
            raise Http404
        try:
            with source.open("rb") as original:
                raw = original.read()
        except OSError as exc:
            raise Http404 from exc
    else:
        return JsonResponse({"error": "Method not allowed."}, status=405)
    try:
        transparent = kind != "banner"
        return HttpResponse(
            branding_preview_bytes(raw, transparent=transparent),
            content_type="image/png" if transparent else "image/jpeg",
        )
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)


@roles("Administrator")
def system_information(request):
    refresh_interval = _system_refresh_interval(request.GET.get("refresh"))
    return render(
        request,
        "system_information.html",
        {
            "system": system_snapshot(),
            "refresh_interval": refresh_interval,
        },
    )


def _system_refresh_interval(value):
    try:
        interval = int(value or 5)
    except (TypeError, ValueError):
        interval = 5
    return interval if interval in {1, 2, 5} else 5


def _system_snapshot_html():
    return render_to_string("_system_snapshot.html", {"system": system_snapshot()})


async def system_information_stream(request):
    if request.method != "GET":
        return JsonResponse({"detail": "Method not allowed."}, status=405)
    user = await request.auser()
    if not user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if not user.is_superuser and user.role != "Administrator":
        raise PermissionDenied

    interval = _system_refresh_interval(request.GET.get("refresh"))

    async def events():
        while True:
            html = await sync_to_async(_system_snapshot_html, thread_sensitive=True)()
            payload = json.dumps({"html": html}, cls=DjangoJSONEncoder)
            yield f"event: snapshot\ndata: {payload}\n\n"
            await asyncio.sleep(interval)

    response = StreamingHttpResponse(events(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache, no-transform"
    response["X-Accel-Buffering"] = "no"
    return response


@login_required
@transaction.atomic
def account(request):
    account_user = request.user
    if request.method == "POST":
        account_user = get_object_or_404(
            User.objects.select_for_update(), pk=request.user.pk, is_active=True
        )
    form = AccountForm(
        request.POST if request.method == "POST" else None, instance=account_user
    )
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.username = user.email.lower()
        fields = ["full_name", "email", "phone", "username"]
        new_password = form.cleaned_data["new_password"]
        if new_password:
            user.set_password(new_password)
            fields.append("password")
        user.save(update_fields=fields)
        messages.success(request, "Your account settings were saved.")
        if new_password:
            update_session_auth_hash(request, user)
        return redirect("account")
    return render(request, "account.html", {"form": form})
