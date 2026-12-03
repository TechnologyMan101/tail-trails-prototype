"""One-shot editor tabs for integration tests whose subject isn't locking."""

from urllib.parse import urlsplit
from uuid import uuid4

from django.conf import settings
from django.test import Client, TestCase
from django.urls import Resolver404, resolve, reverse

from shelter.edit_leases import revision
from shelter.models import Animal, Organization


class EditorClient(Client):
    def post(self, path, data=None, *args, **kwargs):
        try:
            route = resolve(urlsplit(path).path)
        except Resolver404:
            return super().post(path, data, *args, **kwargs)
        if "HTTP_X_EDIT_LEASE" in kwargs:
            return super().post(path, data, *args, **kwargs)
        if route.url_name in ("animal_edit", "animal_edit_suggestion", "animal_delete"):
            target = Animal.objects.filter(pk=route.kwargs["pk"]).first()
        elif route.url_name in ("organization", "branding_preview"):
            target = Organization.objects.first()
        else:
            target = None
        if target is None:
            return super().post(path, data, *args, **kwargs)

        token = str(uuid4())
        endpoint = reverse("edit_lease", args=[target._meta.model_name, target.pk])
        cookie = self.cookies.get(settings.CSRF_COOKIE_NAME)
        csrf = {"HTTP_X_CSRFTOKEN": cookie.value} if cookie else {}
        acquired = super().post(
            endpoint, {"token": token, "action": "acquire", "revision": revision(target)}, **csrf
        )
        if acquired.status_code != 200:
            return super().post(path, data, *args, **kwargs)
        try:
            return super().post(path, data, *args, HTTP_X_EDIT_LEASE=token, **kwargs)
        finally:
            super().post(endpoint, {"token": token, "action": "release"}, **csrf)


class EditorTestCase(TestCase):
    client_class = EditorClient
