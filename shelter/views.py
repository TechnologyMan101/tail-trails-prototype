import asyncio
import hmac
import logging
import json
from uuid import UUID
from decimal import Decimal
from functools import wraps
from pathlib import Path
from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q, Sum, Max, Value, DecimalField, F
from django.db.models.functions import Coalesce, Lower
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
from django.views.decorators.http import require_POST, require_GET
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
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
    start_session,
    discard_session,
    stage_upload,
    save_branding_form,
)
from .diagnostics import system_snapshot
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
from .images import delete_photo_files
from .installation import (
    authorized_setup,
    setup_code,
    complete_demo_setup,
    select_production_setup,
    create_first_admin,
    complete_production_setup,
)
from .listing import animal_results, staff_user
from .history import record_change, snapshot
from .photo_batches import (
    cancel_photo_batch,
    create_photo_batch,
    finalize_photo_batch,
    parse_crop_payload,
)
from .confirmation import AnimalDeleteForm
from .models import PendingPhoto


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


def home(request):
    return render(
        request,
        "home.html",
        {
            "animals": Animal.objects.filter(
                status="Available", is_archived=False
            ).prefetch_related("photos")[:3]
        },
    )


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
            visible = visible.filter(animal__is_archived=False)
            if not request.user.is_authenticated:
                visible = visible.filter(animal__status="Available")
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
            messages.success(request, f"Welcome back, {user.full_name.split()[0]}!")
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
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    return render(
        request,
        "animals.html",
        {
            "animals": page.object_list,
            "page_obj": page,
            "filter_form": form,
            "public": not request.user.is_authenticated,
            "can_archive": staff_user(request.user),
            "include_archived": staff_user(request.user)
            and request.GET.get("include_archived") == "1",
            "sort": request.GET.get("sort", "name_asc"),
            "result_view": "rows" if request.GET.get("view") == "rows" else "cards",
        },
    )


def animal_profile(request, pk):
    animal = get_object_or_404(Animal.objects.prefetch_related("photos"), pk=pk)
    if animal.is_archived and not staff_user(request.user):
        raise Http404
    if not request.user.is_authenticated and animal.status != "Available":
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
            "page_obj": Paginator(entries, 25).get_page(request.GET.get("page")),
        },
    )


@roles("Administrator", "Employee")
def animal_edit(request, pk=None):
    animal = get_object_or_404(Animal, pk=pk) if pk else None
    before = snapshot(animal) if animal else {}
    if request.method == "POST":
        form = AnimalForm(
            request.POST,
            request.FILES,
            instance=animal,
            user=request.user,
            measurement_units=preferred_units(request),
        )
        remove_ids = {
            int(x) for x in request.POST.getlist("remove_photo") if x.isdigit()
        }
        primary_photo_id = request.POST.get("primary_photo", "")
        make_new_primary = request.POST.get("make_new_primary") == "1"
        current_count = (
            animal.photos.exclude(id__in=remove_ids).count() if animal else 0
        )
        uploads = request.FILES.getlist("photos")
        if current_count + len(uploads) > 5:
            form.add_error(
                "photos", "An animal gallery can contain no more than five photos."
            )
        if primary_photo_id and animal:
            if (
                not primary_photo_id.isdigit()
                or not animal.photos.filter(pk=primary_photo_id).exists()
            ):
                form.add_error(
                    "photos", "Choose a cover photo from this animal's gallery."
                )
            elif int(primary_photo_id) in remove_ids:
                form.add_error("photos", "The cover photo cannot also be removed.")
        if make_new_primary and not uploads:
            form.add_error(
                "photos", "Select at least one new photo before making it the cover."
            )
        if form.is_valid():
            try:
                with transaction.atomic():
                    if animal:
                        # Recheck under lock after validation to reject stale editor saves.
                        locked = Animal.objects.select_for_update().get(pk=animal.pk)
                        before = snapshot(locked)
                        if (
                            locked.status == "Deceased"
                            and form.cleaned_data.get("status") != "Deceased"
                        ):
                            raise ValidationError(
                                "This animal was confirmed deceased while you were editing. Reload the record."
                            )
                    obj = form.save(commit=False)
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
                    if not uploads:
                        before_gallery = list(
                            obj.photos.order_by("position", "id").values_list(
                                "pk", flat=True
                            )
                        )
                        if remove_ids:
                            for photo in obj.photos.filter(id__in=remove_ids):
                                delete_photo_files(photo)
                                photo.delete()
                        photos = list(obj.photos.order_by("position", "id"))
                        chosen_id = int(primary_photo_id) if primary_photo_id else None
                        if chosen_id:
                            photos.sort(key=lambda photo: photo.pk != chosen_id)
                        for position, photo in enumerate(photos):
                            photo.position = position
                        AnimalPhoto.objects.bulk_update(photos, ["position"])
                        after_gallery = [photo.pk for photo in photos]
                        if before_gallery != after_gallery:
                            record_change(
                                obj,
                                request.user,
                                action="Gallery updated",
                                details=[
                                    {
                                        "field": "Official photo IDs (cover first)",
                                        "before": ", ".join(map(str, before_gallery)),
                                        "after": ", ".join(map(str, after_gallery)),
                                    }
                                ],
                            )
                    batch = (
                        create_photo_batch(
                            user=request.user,
                            animal=obj,
                            workflow=PhotoUploadBatch.Workflow.STAFF,
                            uploads=uploads,
                            make_primary=make_new_primary,
                            form_data={
                                "remove_ids": sorted(remove_ids),
                                "primary_photo_id": primary_photo_id,
                            },
                        )
                        if uploads
                        else None
                    )
                if batch:
                    messages.success(
                        request,
                        f"{obj.name}’s profile is saved. Crop the uploaded photos next. Canceling discards only these uploads, not the saved profile.",
                    )
                    return redirect("photo_batch_crop", batch_id=batch.pk)
                messages.success(request, f"Animal profile {obj.animal_id} saved.")
                return redirect("animal_profile", pk=obj.pk)
            except ValidationError as exc:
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
        ).first()
        if animal
        else None
    )
    return render(
        request,
        "animal_form.html",
        {
            "form": form,
            "animal": animal,
            "selected_primary_id": selected_primary_id,
            "resumable_batch": resumable,
        },
    )


def _remove_orphan_files(files):
    from django.core.files.storage import default_storage

    for name in files:
        if AnimalPhoto.objects.filter(Q(image=name) | Q(original_image=name)).exists():
            continue
        if SubmissionPhoto.objects.filter(
            Q(image=name) | Q(original_image=name)
        ).exists():
            continue
        if PendingPhoto.objects.filter(original=name).exists():
            continue
        try:
            default_storage.delete(name)
        except OSError:
            logging.getLogger(__name__).exception(
                "Unable to remove an unreferenced image file after animal deletion."
            )


@roles("Administrator")
def animal_delete(request, pk):
    animal = get_object_or_404(Animal, pk=pk)
    form = AnimalDeleteForm(request.POST or None, user=request.user, animal=animal)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            animal = Animal.objects.select_for_update().get(pk=pk)
            files = set()
            for model, query in (
                (AnimalPhoto, {"animal": animal}),
                (SubmissionPhoto, {"submission__animal": animal}),
            ):
                for photo in model.objects.filter(**query):
                    files.update(
                        field.name
                        for field in (photo.image, photo.original_image)
                        if field
                    )
            files.update(
                PendingPhoto.objects.filter(batch__animal=animal).values_list(
                    "original", flat=True
                )
            )
            animal.delete()
            transaction.on_commit(lambda: _remove_orphan_files(files))
        messages.success(request, "Animal record permanently deleted.")
        return redirect("animals")
    return render(request, "animal_delete.html", {"animal": animal, "form": form})


@roles("Administrator", "Employee")
def hour_delete(request, pk):
    entry = get_object_or_404(
        VolunteerHour.objects.select_related("user"), pk=pk, user__role="Volunteer"
    )
    if request.method == "POST" and request.POST.get("confirm") == "on":
        with transaction.atomic():
            user = get_object_or_404(
                User.objects.select_for_update(), pk=entry.user_id, role="Volunteer"
            )
            get_object_or_404(VolunteerHour, pk=pk, user=user).delete()
        messages.success(
            request, "Activity deleted. The manual adjustment was preserved."
        )
        return redirect(f"{reverse('volunteer_hours')}?user_id={user.pk}")
    return render(
        request,
        "hour_delete.html",
        {"entry": entry, "needs_confirmation": request.method == "POST"},
    )


@roles("Volunteer")
def submit_update(request, pk):
    animal = get_object_or_404(
        Animal.objects.prefetch_related("photos"), pk=pk, is_archived=False
    )
    if request.method == "POST":
        form = SubmissionForm(request.POST, request.FILES)
        if form.is_valid():
            uploads = request.FILES.getlist("photos")
            if uploads:
                try:
                    batch = create_photo_batch(
                        user=request.user,
                        animal=animal,
                        workflow=PhotoUploadBatch.Workflow.VOLUNTEER,
                        uploads=uploads,
                        form_data={
                            key: form.cleaned_data.get(key, "")
                            for key in (
                                "observations",
                                "temperament",
                                "good_with",
                                "energy_level",
                                "notes",
                            )
                        },
                    )
                    messages.success(
                        request,
                        "Upload complete. Crop each photo before submitting your update.",
                    )
                    return redirect("photo_batch_crop", batch_id=batch.pk)
                except ValidationError as exc:
                    form.add_error("photos", " ".join(exc.messages))
            else:
                submission = form.save(commit=False)
                submission.animal = animal
                submission.user = request.user
                submission.save()
                messages.success(request, "Your update was submitted for staff review.")
                return redirect("submissions")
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
    ).first()
    return render(
        request,
        "submit.html",
        {"animal": animal, "form": form, "resumable_batch": resumable},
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
    if request.method == "POST":
        if timezone.now() >= batch.expires_at:
            messages.error(request, "This photo crop session has expired.")
        else:
            try:
                payload = parse_crop_payload(request.POST, list(batch.photos.all()))
                result_kind, result_id = finalize_photo_batch(
                    batch.pk, request.user, payload
                )
                messages.success(request, "All photo crops were saved.")
                return (
                    redirect("animal_profile", pk=result_id)
                    if result_kind == "animal"
                    else redirect("submissions")
                )
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
                batch.refresh_from_db()
    return render(
        request,
        "photo_batch_crop.html",
        {
            "batch": batch,
            "server_now": timezone.now().isoformat(),
            "landscape_ratio": max(settings.PHOTO_WEB_SIZE)
            / min(settings.PHOTO_WEB_SIZE),
        },
    )


@login_required
def photo_batch_preview(request, batch_id, photo_id):
    batch = get_object_or_404(PhotoUploadBatch, pk=batch_id, user=request.user)
    photo = get_object_or_404(batch.photos, pk=photo_id)
    photo.original.open("rb")
    try:
        raw = photo.original.read()
    finally:
        photo.original.close()
    return HttpResponse(branding_preview_bytes(raw), content_type="image/jpeg")


@require_POST
@login_required
def photo_batch_cancel(request, batch_id):
    batch = get_object_or_404(PhotoUploadBatch, pk=batch_id, user=request.user)
    animal_id = batch.animal_id
    workflow = batch.workflow
    if not cancel_photo_batch(batch):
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
                for name in ("observations", "temperament", "good_with", "energy_level", "notes")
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
    page = Paginator(choices, 20).get_page(request.GET.get("page"))
    return JsonResponse(
        {
            "results": [
                {
                    "id": str(a.pk),
                    "name": a.name,
                    "animal_id": a.animal_id,
                    "label": f"{a.name} · {a.animal_id}",
                }
                for a in page.object_list
            ],
            "count": page.paginator.count,
            "page": page.number,
            "has_previous": page.has_previous(),
            "has_next": page.has_next(),
            "start": page.start_index(),
            "end": page.end_index(),
        }
    )


@roles("Administrator", "Employee", "Volunteer")
def submissions(request):
    volunteer_view = request.user.role == "Volunteer" and not request.user.is_superuser
    base = Submission.objects.select_related(
        "animal", "user", "reviewed_by"
    ).prefetch_related("photos", "animal__photos")
    selected_animal = None
    animal_query = ""
    if volunteer_view:
        data = base.filter(user=request.user)
        counts, status = {}, ""
    else:
        animal_id = request.GET.get("animal", "")
        animal_query = request.GET.get("animal_query", "").strip()[:160]
        if animal_id:
            # An invalid or deleted selection must not silently broaden the queue.
            try:
                pk = int(animal_id)
                if not 0 < pk <= 2**63 - 1:
                    raise ValueError
            except (ValueError, TypeError):
                base = base.none()
            else:
                selected_animal = Animal.objects.filter(pk=pk).first()
                base = base.filter(animal_id=pk)
        elif animal_query:
            base = base.filter(
                Q(animal__name__icontains=animal_query)
                | Q(animal__animal_id__icontains=animal_query)
            )
        status = request.GET.get("status", "Pending")
        if status not in {"Pending", "Approved", "Rejected"}:
            status = "Pending"
        counts = {
            value: base.filter(status=value).count()
            for value in ("Pending", "Approved", "Rejected")
        }
        data = base.filter(status=status)
    page = Paginator(data, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "submissions.html",
        {
            "submissions": page.object_list,
            "page_obj": page,
            "status": status,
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


@require_POST
@roles("Administrator", "Employee")
def review_submission(request, pk, action):
    with transaction.atomic():
        submission = get_object_or_404(
            Submission.objects.select_for_update().prefetch_related("photos"),
            pk=pk,
            status="Pending",
        )
        animal = Animal.objects.select_for_update().get(pk=submission.animal_id)
        if action == "approve":
            submitted_photos = submission.photos.order_by("pk")
            selected_ids = {
                int(x) for x in request.POST.getlist("approve_photo") if x.isdigit()
            }
            selected_photos = list(submitted_photos.filter(pk__in=selected_ids))
            remove_ids = {
                int(x) for x in request.POST.getlist("replace_photo") if x.isdigit()
            }
            official_photos = animal.photos.order_by("position", "id")
            valid_remove_ids = set(
                official_photos.filter(pk__in=remove_ids).values_list("pk", flat=True)
            )
            remaining = official_photos.exclude(pk__in=valid_remove_ids).count()
            if remaining + len(selected_photos) > 5:
                messages.error(
                    request,
                    "Select fewer submitted photos or enough official photos to keep the gallery at five or fewer.",
                )
                return redirect(f"{reverse('submissions')}?status=Pending")
            for photo in official_photos.filter(pk__in=valid_remove_ids):
                delete_photo_files(photo)
                photo.delete()
            additions = [submission.observations]
            if submission.temperament or submission.good_with:
                additions.append(
                    f"Observed: {submission.temperament}; Good with: {submission.good_with}"
                )
            before = snapshot(animal)
            animal.behavior_notes = "\n".join(
                x for x in [animal.behavior_notes, *additions] if x
            )
            animal.general_notes = "\n".join(
                x for x in [animal.general_notes, submission.notes] if x
            )
            animal.save(update_fields=["behavior_notes", "general_notes", "updated_at"])
            start = animal.photos.count()
            for offset, photo in enumerate(selected_photos):
                AnimalPhoto.objects.create(
                    animal=animal,
                    image=photo.image.name,
                    original_image=photo.original_image.name,
                    original_filename=photo.original_filename,
                    position=start + offset,
                )
            record_change(
                animal,
                request.user,
                before=before,
                action="Volunteer contribution approved",
                details=[
                    {
                        "field": "Gallery",
                        "before": "",
                        "after": f"Added {len(selected_photos)} contributed photo(s); removed {len(valid_remove_ids)} official photo(s).",
                    }
                ],
            )
            submission.status = "Approved"
        elif action == "reject":
            submission.status = "Rejected"
            submission.rejection_reason = request.POST.get("reason", "").strip()
        else:
            from django.http import Http404

            raise Http404
        submission.reviewed_by = request.user
        submission.reviewed_at = timezone.now()
        submission.save()
    messages.success(request, f"Submission {submission.status.lower()}.")
    return redirect(f"{reverse('submissions')}?status={submission.status}")


@roles("Administrator", "Employee")
@transaction.atomic
def volunteer_hours(request):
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
    q = request.GET.get("q", "").strip()
    if q:
        id_text = q.upper().removeprefix("V-")
        match = Q(full_name__icontains=q)
        if id_text.isdigit():
            match |= Q(pk=int(id_text))
        volunteers = volunteers.filter(match)
    sort = request.GET.get("sort", "name")
    orders = {
        "name": "full_name",
        "id": "pk",
        "hours": "hours_total",
        "last": "last_activity",
    }
    key = orders.get(sort.lstrip("-"), "full_name")
    volunteers = volunteers.order_by(("-" if sort.startswith("-") else "") + key, "pk")
    page = Paginator(volunteers, 20).get_page(request.GET.get("page"))
    selected_id = (
        request.POST.get("user_id")
        or request.GET.get("user_id")
        or (page.object_list[0].pk if page.object_list else None)
    )
    selected = (
        get_object_or_404(User, role="Volunteer", pk=selected_id)
        if selected_id
        else None
    )
    if request.method == "POST" and selected:
        selected = get_object_or_404(
            User.objects.select_for_update(), pk=selected.pk, role="Volunteer"
        )
        entry = (
            get_object_or_404(
                VolunteerHour, pk=request.POST.get("hour_id"), user=selected
            )
            if request.POST.get("hour_id")
            else VolunteerHour(user=selected)
        )
        form = VolunteerHourForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            messages.success(request, "Volunteer hours saved.")
            return redirect(f"{reverse('volunteer_hours')}?user_id={selected.pk}")
    else:
        entry = (
            get_object_or_404(VolunteerHour, pk=request.GET.get("edit"), user=selected)
            if selected and request.GET.get("edit")
            else None
        )
        form = VolunteerHourForm(instance=entry)
    return render(
        request,
        "hours.html",
        {
            "volunteers": page.object_list,
            "page_obj": page,
            "sort": sort,
            "columns": [
                {"label": label, "next_sort": "-" + key if sort == key else key}
                for key, label in [
                    ("name", "Volunteer"),
                    ("id", "Volunteer ID"),
                    ("hours", "Total Hours"),
                    ("last", "Last Activity"),
                ]
            ],
            "selected": selected,
            "entries": selected.hour_entries.all() if selected else [],
            "form": form,
            "editing_entry": entry if selected else None,
        },
    )


@roles("Administrator")
@transaction.atomic
def manage_users(request):
    selected_id = (
        request.POST.get("id") if request.method == "POST" else request.GET.get("edit")
    )
    instance = (
        get_object_or_404(User.objects.select_for_update(), pk=selected_id)
        if selected_id
        else None
    )
    form = UserManageForm(request.POST or None, instance=instance)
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
        messages.success(request, "User account saved.")
        return redirect("users")
    users = User.objects.annotate(
        recorded_total=Coalesce(
            Sum("hour_entries__hours"),
            Value(Decimal("0")),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
    ).annotate(hours_total=F("recorded_total") + F("manual_adjustment"))
    q = request.GET.get("q", "").strip()
    if q:
        users = users.filter(Q(full_name__icontains=q) | Q(email__icontains=q))
    role = request.GET.get("role", "")
    if role in User.Role.values:
        users = users.filter(role=role)
    status = request.GET.get("status", "")
    if status in {"active", "inactive"}:
        users = users.filter(is_active=status == "active")
    sort = request.GET.get("sort", "name")
    orders = {
        "name": "full_name",
        "email": "email",
        "role": "role",
        "status": "is_active",
        "hours": "hours_total",
    }
    key = orders.get(sort.lstrip("-"), "full_name")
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
            "columns": [
                {"label": label, "next_sort": "-" + key if sort == key else key}
                for key, label in [
                    ("name", "Name"),
                    ("email", "Email"),
                    ("role", "Role"),
                    ("status", "Status"),
                    ("hours", "Volunteer hours"),
                ]
            ],
            "form": form,
            "editing_user": instance,
        },
    )


@roles("Administrator")
def user_status(request, pk):
    if request.method == "POST":
        return user_toggle(request, pk)
    return render(
        request, "user_status.html", {"target": get_object_or_404(User, pk=pk)}
    )


@require_POST
@roles("Administrator")
def user_toggle(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target == request.user:
        messages.error(request, "You cannot deactivate your own account.")
    elif request.POST.get("confirm") != "on":
        messages.error(request, "Confirm the account status change before continuing.")
    else:
        target.is_active = not target.is_active
        target.save(update_fields=["is_active"])
        messages.success(request, "Account status updated.")
    return redirect("users")


@roles("Administrator")
@never_cache
def organization(request):
    org = Organization.current()
    initial = None
    if request.method == "GET":
        draft = request.session.pop("branding_field_draft", {})
        if draft.get("user") == request.user.pk:
            initial = draft.get("values")
    form = OrganizationForm(
        request.POST or None, request.FILES or None, instance=org, initial=initial
    )
    context = {
        "form": form,
        "branding_banner_ratio": settings.BRANDING_BANNER_SIZE[0]
        / settings.BRANDING_BANNER_SIZE[1],
        "branding_max_size": settings.BRANDING_MAX_SIZE_MB,
        "branding_timeout_seconds": max(1, settings.PHOTO_BATCH_TTL_MINUTES) * 60,
        "preview_animals": Animal.objects.filter(
            status="Available", is_archived=False
        ).prefetch_related("photos")[:2],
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
        return render(request, "organization.html", context)

    if request.method == "POST" and form.is_valid():
        try:
            org = save_branding_form(request, form)
        except ValidationError as exc:
            form.add_error(None, exc)
            return invalid_response()
        favicon_urls(org, force=True)
        messages.success(request, "Organization settings saved.")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"redirect_url": reverse("organization")})
        return redirect("organization")
    if request.method == "POST":
        return invalid_response()
    return render(request, "organization.html", context)


@roles("Administrator")
@never_cache
def branding_preview(request, kind):
    if kind not in {"logo", "banner", "favicon"}:
        raise Http404
    if request.method == "POST":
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
            if request.POST.get("preserve_fields") == "1":
                request.session["branding_field_draft"] = {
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
            return JsonResponse({"discarded": True})
        upload = request.FILES.get("image")
        if not upload:
            return JsonResponse({"error": "Choose an image to preview."}, status=400)
        try:
            pending = stage_upload(request, kind, upload)
        except ValidationError as exc:
            return JsonResponse({"error": " ".join(exc.messages)}, status=400)
        return JsonResponse(
            {
                "pending_token": str(pending.pk),
                "preview_url": reverse("branding_preview", args=[kind])
                + "?pending="
                + str(pending.pk),
            }
        )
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
                    pending.preview.open("rb"), content_type="image/jpeg"
                )
            except OSError:
                raise Http404
        org = Organization.current()
        source = getattr(org, f"{kind}_original") or getattr(org, kind)
        if not source:
            raise Http404
        source.open("rb")
        try:
            raw = source.read()
        finally:
            source.close()
    else:
        return JsonResponse({"error": "Method not allowed."}, status=405)
    try:
        return HttpResponse(branding_preview_bytes(raw), content_type="image/jpeg")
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
def account(request):
    form = AccountForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.username = user.email.lower()
        if form.cleaned_data.get("new_password"):
            user.set_password(form.cleaned_data["new_password"])
        user.save()
        messages.success(request, "Account settings saved.")
        if form.cleaned_data.get("new_password"):
            login(request, user)
        return redirect("account")
    return render(request, "account.html", {"form": form})
