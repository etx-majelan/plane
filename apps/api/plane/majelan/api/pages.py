# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Pages in the public API: the routes plane-sdk and the Plane MCP server call (docs/fork/pages-api.md)"""

import base64
import json

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import Prefetch, Q
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.response import Response

from plane.api.serializers.base import BaseSerializer
from plane.api.views.base import BaseAPIView
from plane.app.permissions import ROLE
from plane.app.serializers import PageBinaryUpdateSerializer
from plane.app.views.page.base import unarchive_archive_page_and_descendants
from plane.bgtasks.page_transaction_task import page_transaction
from plane.bgtasks.page_version_task import track_page_version
from plane.db.models import Page, ProjectMember, ProjectPage, UserFavorite, UserRecentVisit, WorkspaceMember
from plane.utils.content_validator import validate_html_content
from plane.utils.exception_logger import log_exception
from plane.utils.url import normalize_url_path

from .features import BODY_ERROR

UPDATE_FIELDS = {"name", "description_html"}
# Create fields of the SDK that this fork cannot honour: refused rather than dropped silently.
REFUSED_ON_CREATE = {
    "parent_id": "Nested pages are not supported",
    "collection_id": "Collections are not supported",
    "archived_at": "Archive the page with its archive route",
}


class LiveUnavailable(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "The live server did not answer, nothing was changed"


def call_live(path: str, payload: dict) -> requests.Response:
    """POST to the live server, which owns the documents; raises LiveUnavailable when it does not accept the call"""
    if not settings.LIVE_URL:
        raise LiveUnavailable()
    try:
        response = requests.post(
            normalize_url_path(f"{settings.LIVE_URL}/page-content/{path}"),
            json=payload,
            headers={"live-server-secret-key": settings.LIVE_SERVER_SECRET_KEY},
            timeout=(3, 20),
        )
        response.raise_for_status()
        return response
    except requests.RequestException as e:
        log_exception(e)
        raise LiveUnavailable() from e


def publish_update(page_id: str, update: str):
    try:
        call_live("publish/", {"page_id": page_id, "update": update})
    except LiveUnavailable:
        # shortcut: the page is saved but an editor open on it keeps the old text and can save it back,
        # retry from a task if live ever proves this unreliable
        pass


def member_links(user, slug, project_id=None):
    """The user's memberships of the workspace's live projects, or of one project"""
    memberships = ProjectMember.objects.filter(
        member=user,
        is_active=True,
        workspace__slug=slug,
        project__archived_at__isnull=True,
        project__deleted_at__isnull=True,
    )
    return memberships.filter(project_id=project_id) if project_id else memberships


def visible_pages(user, slug, project_id=None):
    """The pages the web shows this user: their own, and the public ones unless they are a restricted guest"""
    memberships = member_links(user, slug, project_id)
    reads_all = memberships.filter(Q(role__gt=ROLE.GUEST.value) | Q(project__guest_view_all_features=True))

    def pages_of(links):
        return ProjectPage.objects.filter(project_id__in=links.values("project_id")).values("page_id")

    return Page.objects.filter(workspace__slug=slug, parent__isnull=True).filter(
        Q(owned_by=user, id__in=pages_of(memberships)) | Q(access=Page.PUBLIC_ACCESS, id__in=pages_of(reads_all))
    )


class PageSerializer(BaseSerializer):
    name = serializers.CharField()
    projects = serializers.SerializerMethodField()
    parent_id = serializers.UUIDField(read_only=True)
    # Part of the SDK's contract, features this edition does not have
    anchor = serializers.ReadOnlyField(default=None)
    collection_id = serializers.ReadOnlyField(default=None)
    page_collection_id = serializers.ReadOnlyField(default=None)

    class Meta:
        model = Page
        fields = [
            "id",
            "name",
            "description_html",
            "description_stripped",
            "access",
            "color",
            "is_locked",
            "archived_at",
            "view_props",
            "logo_props",
            "external_id",
            "external_source",
            "owned_by",
            "workspace",
            "projects",
            "parent_id",
            "anchor",
            "collection_id",
            "page_collection_id",
            "created_at",
            "updated_at",
            "created_by",
            "updated_by",
        ]
        read_only_fields = [
            "description_stripped",
            "archived_at",
            "owned_by",
            "workspace",
            "created_at",
            "updated_at",
            "created_by",
            "updated_by",
        ]

    def get_projects(self, page):
        return [str(link.project_id) for link in page.project_pages.all()]

    def validate_description_html(self, value):
        return clean_html(value)

    def validate(self, data):
        refused = {key: [message] for key, message in REFUSED_ON_CREATE.items() if self.initial_data.get(key)}
        if refused:
            raise ValidationError(refused)
        return data


class PageListSerializer(PageSerializer):
    """Without the bodies: a page can hold megabytes"""

    class Meta(PageSerializer.Meta):
        fields = [f for f in PageSerializer.Meta.fields if f not in ("description_html", "description_stripped")]


def clean_html(value) -> str:
    if not isinstance(value, str):
        raise ValidationError("Not a valid string.")
    is_valid, error, clean = validate_html_content(value)
    if not is_valid:
        raise ValidationError(error)
    return clean or "<p></p>"


def with_projects(pages):
    return pages.prefetch_related(Prefetch("project_pages", queryset=ProjectPage.objects.order_by("created_at")))


class PageBaseEndpoint(BaseAPIView):
    """Serves the workspace and the project routes; project_id is None on the first"""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        slug, project_id = kwargs["slug"], kwargs.get("project_id")
        is_member = WorkspaceMember.objects.filter(member=request.user, workspace__slug=slug, is_active=True).exists()
        if not is_member or (project_id and not member_links(request.user, slug, project_id).exists()):
            raise PermissionDenied("You don't have the required permissions.")

    def visible(self):
        return visible_pages(self.request.user, self.kwargs["slug"], self.kwargs.get("project_id"))

    def require(self, page, role):
        """The page's owner, or a member with at least this role in one of its projects (the one of the URL, if any)"""
        if page.owned_by_id == self.request.user.id:
            return
        links = member_links(self.request.user, self.kwargs["slug"], self.kwargs.get("project_id"))
        pages = ProjectPage.objects.filter(page=page).values("project_id")
        if not links.filter(project_id__in=pages, role__gte=role.value).exists():
            raise PermissionDenied("You don't have the required permissions.")

    def detail(self, page_id, code=status.HTTP_200_OK):
        page = with_projects(self.visible()).get(pk=page_id)
        return Response(PageSerializer(page, fields=self.fields).data, status=code)


class PageListCreateEndpoint(PageBaseEndpoint):
    def get(self, request, slug, project_id=None):
        return self.paginate(
            request=request,
            queryset=with_projects(self.visible()).defer(
                "description_binary", "description_html", "description_json", "description_stripped"
            ),
            order_by="-created_at",
            on_results=lambda pages: PageListSerializer(pages, many=True, fields=self.fields).data,
        )

    def post(self, request, slug, project_id=None):
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        if project_id is None:
            return Response(
                {"error": "Pages belong to a project here, pass a project_id"}, status=status.HTTP_400_BAD_REQUEST
            )
        membership = member_links(request.user, slug, project_id).get()
        if membership.role < ROLE.MEMBER.value:
            raise PermissionDenied("You don't have the required permissions.")
        serializer = PageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            # No binary yet: the live server makes it from the HTML when the page is first opened
            page = serializer.save(owned_by=request.user, workspace_id=membership.workspace_id)
            ProjectPage.objects.create(page=page, project_id=project_id, workspace_id=membership.workspace_id)
            transaction.on_commit(
                lambda: page_transaction.delay(
                    new_description_html=page.description_html, old_description_html=None, page_id=str(page.id)
                )
            )
        return self.detail(page.id, status.HTTP_201_CREATED)


class PageDetailEndpoint(PageBaseEndpoint):
    def get(self, request, slug, page_id, project_id=None):
        return self.detail(page_id)

    @transaction.atomic
    def put(self, request, slug, page_id, project_id=None):
        page = self.visible().select_for_update(of=("self",)).get(pk=page_id)
        self.require(page, ROLE.MEMBER)
        changes = self.validated_changes(request.data)
        if page.is_locked or page.archived_at:
            reason = "locked" if page.is_locked else "archived"
            return Response({"error": f"The page is {reason}"}, status=status.HTTP_400_BAD_REQUEST)

        # Live computes the new document from the stored one, so what did not change merges with open editors.
        # shortcut: an editor save already on its way to the API when this lock is taken still wins,
        # compare the state vectors on save if it ever happens
        binary = base64.b64encode(page.description_binary).decode() if page.description_binary else None
        document = call_live(
            "",
            {
                "current": {
                    "binary": binary,
                    "html": None if binary else page.description_html,
                    "name": page.name,
                },
                **({"html": changes["description_html"]} if "description_html" in changes else {}),
                **({"name": changes["name"]} if "name" in changes else {}),
            },
        ).json()

        old_html = page.description_html
        page.name = changes.get("name", page.name)
        serializer = PageBinaryUpdateSerializer(page, data=document)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        page_id, user_id, new_html = str(page.id), str(request.user.id), page.description_html

        def after_commit():
            publish_update(page_id, document["update"])
            page_transaction.delay(new_description_html=new_html, old_description_html=old_html, page_id=page_id)
            track_page_version.delay(
                page_id=page_id, existing_instance=json.dumps({"description_html": old_html}), user_id=user_id
            )

        transaction.on_commit(after_commit)
        return self.detail(page_id)

    @staticmethod
    def validated_changes(data) -> dict:
        if not isinstance(data, dict) or not data or set(data) - UPDATE_FIELDS:
            raise ValidationError({"error": "Send name, description_html or both, and nothing else"})
        changes = {}
        if "name" in data:
            changes["name"] = serializers.CharField().run_validation(data["name"])
        if "description_html" in data:
            changes["description_html"] = clean_html(data["description_html"])
        return changes

    @transaction.atomic
    def delete(self, request, slug, page_id, project_id=None):
        page = self.visible().select_for_update(of=("self",)).get(pk=page_id)
        self.require(page, ROLE.ADMIN)
        if page.archived_at is None:
            return Response(
                {"error": "The page should be archived before deleting"}, status=status.HTTP_400_BAD_REQUEST
            )
        Page.objects.filter(parent=page).update(parent=None)
        page.delete()
        UserFavorite.objects.filter(workspace__slug=slug, entity_type="page", entity_identifier=page_id).delete()
        UserRecentVisit.objects.filter(workspace__slug=slug, entity_name="page", entity_identifier=page_id).delete(
            soft=False
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class PageArchiveEndpoint(PageBaseEndpoint):
    def post(self, request, slug, page_id, project_id=None):
        self.require(self.visible().get(pk=page_id), ROLE.ADMIN)
        UserFavorite.objects.filter(workspace__slug=slug, entity_type="page", entity_identifier=page_id).delete()
        unarchive_archive_page_and_descendants(page_id, timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)

    def delete(self, request, slug, page_id, project_id=None):
        self.require(self.visible().get(pk=page_id), ROLE.ADMIN)
        unarchive_archive_page_and_descendants(page_id, None)
        return Response(status=status.HTTP_204_NO_CONTENT)
