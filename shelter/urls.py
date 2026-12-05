from django.urls import path
from . import photo_viewer, pwa, upload_views, views
from .edit_leases import edit_lease

urlpatterns = [
    path("edit-lease/<str:scope>/<int:pk>", edit_lease, name="edit_lease"),
    path("photos/view", photo_viewer.photo_viewer, name="photo_viewer"),
    path("uploads/start", upload_views.start, name="upload_start"),
    path("uploads/<uuid:transfer_id>", upload_views.status, name="upload_status"),
    path(
        "uploads/<uuid:transfer_id>/files/<uuid:file_id>",
        upload_views.chunk,
        name="upload_chunk",
    ),
    path(
        "uploads/<uuid:transfer_id>/complete",
        upload_views.complete,
        name="upload_complete",
    ),
    path(
        "uploads/<uuid:transfer_id>/discard",
        upload_views.discard,
        name="upload_discard",
    ),
    path("setup", views.setup_instance, name="setup"),
    path("", views.home, name="home"),
    path("manifest.webmanifest", pwa.manifest, name="pwa_manifest"),
    path("service-worker.js", pwa.worker, name="pwa_worker"),
    path("offline", pwa.offline, name="pwa_offline"),
    path("healthz", views.healthz, name="healthz"),
    path("login", views.sign_in, name="login"),
    path("logout", views.sign_out, name="logout"),
    path("animals", views.animals, name="animals"),
    path("animals/search-options", views.animal_search_options, name="animal_search_options"),
    path("animals/new", views.animal_edit, name="animal_new"),
    path("animals/<int:pk>", views.animal_profile, name="animal_profile"),
    path("animals/<int:pk>/edit", views.animal_edit, name="animal_edit"),
    path("animals/<int:pk>/edit/suggestion/<int:suggestion_id>", views.animal_edit, name="animal_edit_suggestion"),
    path("animals/<int:pk>/history", views.animal_history, name="animal_history"),
    path("animals/<int:pk>/submit", views.submit_update, name="submit_update"),
    path("animals/<int:pk>/photo-duplicates", upload_views.photo_duplicates, name="photo_duplicates"),
    path("submissions", views.submissions, name="submissions"),
    path(
        "contributions/<int:pk>", views.contribution_detail, name="contribution_detail"
    ),
    path("submission-photos/review", views.review_photos, name="review_photos"),
    path(
        "submissions/animals",
        views.submission_animal_search,
        name="submission_animal_search",
    ),
    path(
        "submissions/<int:pk>/reject",
        views.reject_submission,
        name="reject_submission",
    ),
    path("hours", views.volunteer_hours, name="volunteer_hours"),
    path("hours/search-options", views.volunteer_search_options, name="volunteer_search_options"),
    path("my-activities", views.my_activities, name="my_activities"),
    path("users", views.manage_users, name="users"),
    path("users/new", views.user_editor, name="user_new"),
    path("users/<int:pk>/edit", views.user_editor, name="user_edit"),
    path("users/search-options", views.user_search_options, name="user_search_options"),
    path("users/<int:pk>/status", views.user_status, name="user_status"),
    path("organization", views.organization, name="organization"),
    path("organization/original/<str:kind>", views.branding_original, name="branding_original"),
    path(
        "organization/preview/<str:kind>",
        views.branding_preview,
        name="branding_preview",
    ),
    path(
        "photo-batches/<uuid:batch_id>", views.photo_batch_crop, name="photo_batch_crop"
    ),
    path(
        "photo-batches/<uuid:batch_id>/photos/<int:photo_id>/preview",
        views.photo_batch_preview,
        name="photo_batch_preview",
    ),
    path(
        "photo-batches/<uuid:batch_id>/cancel",
        views.photo_batch_cancel,
        name="photo_batch_cancel",
    ),
    path("system", views.system_information, name="system_information"),
    path(
        "system/stream",
        views.system_information_stream,
        name="system_information_stream",
    ),
    path("account", views.account, name="account"),
    path("media/<path:path>", views.media_file, name="media_file"),
    path(
        "backend/photos/<str:kind>/<int:pk>/original",
        views.original_photo,
        name="original_photo",
    ),
]
