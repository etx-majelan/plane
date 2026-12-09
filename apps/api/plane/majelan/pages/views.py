# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Session routes of the web: a page's status, the pages citing a work item, the project's status mapping"""

from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Issue, Page, Project
from plane.majelan.github.keys import find_keys
from plane.majelan.github.views import bad_request, validate_state_mapping
from plane.majelan.pages.automation import (
    STATUSES,
    OpenThreads,
    effective_mapping,
    page_status,
    set_status,
    title_work_items,
)
from plane.majelan.pages.models import PageStatus, PageStatusSettings


def visible_pages(user, project_id):
    """The project's pages the user can open: public ones and the user's private ones"""
    return Page.objects.filter(
        Q(access=Page.PUBLIC_ACCESS) | Q(owned_by=user),
        project_pages__project_id=project_id,
        project_pages__deleted_at__isnull=True,
    )


def status_detail(page: Page, user, title: str | None = None) -> dict:
    return {
        "status": page_status(page),
        "work_items": [
            {
                "id": str(issue.id),
                "project_id": str(issue.project_id),
                "sequence_id": issue.sequence_id,
                "name": issue.name,
                "state_id": str(issue.state_id) if issue.state_id else None,
            }
            for issue in title_work_items(page, user, title)
        ],
    }


class PageStatusEndpoint(BaseAPIView):
    def page(self, request, slug, project_id, page_id) -> Page | None:
        return (
            visible_pages(request.user, project_id)
            .filter(pk=page_id, workspace__slug=slug)
            .select_related("workspace")
            .first()
        )

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id, page_id):
        page = self.page(request, slug, project_id, page_id)
        if page is None:
            return Response({"error": "Page not found"}, status=status.HTTP_404_NOT_FOUND)
        # The web sends the title on screen, which Plane saves a few seconds after typing.
        return Response(status_detail(page, request.user, request.query_params.get("title")))

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def patch(self, request, slug, project_id, page_id):
        page = self.page(request, slug, project_id, page_id)
        if page is None:
            return Response({"error": "Page not found"}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        new_status, title = data.get("status"), data.get("title")
        if new_status not in STATUSES:
            return bad_request(f"status is one of {', '.join(STATUSES)}")
        if title is not None and not isinstance(title, str):
            return bad_request("title is a string")
        if page.archived_at:
            return bad_request("An archived page cannot change status")
        try:
            set_status(page, new_status, request.user, title)
        except OpenThreads as error:
            return Response(
                {"error": "Resolve the page's open discussions first", "open_threads": error.count},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status_detail(page, request.user, title))


class IssuePagesEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id, issue_id):
        issue = Issue.objects.select_related("project").get(pk=issue_id, project_id=project_id, workspace__slug=slug)
        keys = {f"{issue.project.identifier}-{issue.sequence_id}".upper()}
        if issue.external_source == "jira" and issue.external_id:
            keys.add(issue.external_id.upper())
        text_match = Q(pk__in=[])
        for key in keys:
            text_match |= Q(name__icontains=key) | Q(description_html__icontains=key)
        # icontains narrows the search; find_keys drops longer keys (PROJ-123 for PROJ-12). No DISTINCT needed: a page
        # has one live ProjectPage per project.
        cited = []
        for page in visible_pages(request.user, project_id).filter(text_match).only("id", "name", "description_html"):
            drives = bool(keys & set(find_keys(page.name)))
            if drives or keys & set(find_keys(page.description_html)):
                cited.append((page, drives))
        statuses = dict(
            PageStatus.objects.filter(page_id__in=[page.id for page, _ in cited]).values_list("page_id", "status")
        )
        rows = [
            {
                "id": str(page.id),
                "name": page.name,
                "status": statuses.get(page.id, PageStatus.Status.DRAFT),
                "drives": drives,
            }
            for page, drives in cited
        ]
        return Response(sorted(rows, key=lambda page: (not page["drives"], page["name"].lower())))


class PageStatusSettingsEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id):
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        return Response({"state_mapping": effective_mapping(project)})

    @allow_permission([ROLE.ADMIN])
    def patch(self, request, slug, project_id):
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        mapping = request.data.get("state_mapping") if isinstance(request.data, dict) else None
        error = validate_state_mapping(project, mapping, STATUSES, "page statuses")
        if error:
            return bad_request(error)
        PageStatusSettings.objects.update_or_create(project=project, defaults={"state_mapping": mapping})
        return Response({"state_mapping": effective_mapping(project)})
