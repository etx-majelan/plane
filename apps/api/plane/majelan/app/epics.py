# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views import (
    IssueActivityEndpoint,
    IssueArchiveViewSet,
    IssueDetailEndpoint,
    IssueListEndpoint,
    IssuePaginatedViewSet,
    IssueViewSet,
    SubIssuesEndpoint,
)
from plane.db.models import Issue, Project
from plane.majelan.api.epics import unparent_children
from plane.majelan.epic_type import get_epic_type

EPIC_PARENT_ERROR = {"error": "An epic cannot be the parent of an epic"}


def has_epic_parent(data):
    # IssueCreateSerializer writes the parent from either key.
    parents = [data[key] for key in ("parent_id", "parent") if data.get(key)]
    return Issue.objects.filter(pk__in=parents, type__is_epic=True).exists()


class EpicsOnly:
    """Narrows an upstream issue view to the project's epics."""

    def get_queryset(self):
        return super().get_queryset().filter(type__is_epic=True)

    def filter_queryset(self, queryset):
        return super().filter_queryset(queryset).filter(type__is_epic=True)


class EpicViewSet(EpicsOnly, IssueViewSet):
    # No PUT: upstream's update would skip the type and parent checks below.
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # Upstream retrieve and destroy read Issue.objects, not get_queryset.
        if "pk" in kwargs:
            Issue.objects.get(
                pk=kwargs["pk"], project_id=kwargs["project_id"], workspace__slug=kwargs["slug"], type__is_epic=True
            )

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def create(self, request, slug, project_id):
        epic_type = get_epic_type(Project.objects.get(workspace__slug=slug, pk=project_id))
        if epic_type is None:
            return Response({"error": "Epics are disabled for this project"}, status=status.HTTP_400_BAD_REQUEST)
        if has_epic_parent(request.data):
            return Response(EPIC_PARENT_ERROR, status=status.HTTP_400_BAD_REQUEST)
        request.data.pop("type_id", None)
        request.data["type"] = str(epic_type.id)
        return super().create(request, slug=slug, project_id=project_id)

    @allow_permission(allowed_roles=[ROLE.ADMIN, ROLE.MEMBER], creator=True, model=Issue)
    def partial_update(self, request, slug, project_id, pk=None):
        if has_epic_parent(request.data):
            return Response(EPIC_PARENT_ERROR, status=status.HTTP_400_BAD_REQUEST)
        # An epic is not turned into a plain work item through this route.
        request.data.pop("type", None)
        request.data.pop("type_id", None)
        return super().partial_update(request, slug=slug, project_id=project_id, pk=pk)

    @allow_permission([ROLE.ADMIN], creator=True, model=Issue)
    def destroy(self, request, slug, project_id, pk=None):
        unparent_children(request, project_id, pk)
        return super().destroy(request, slug=slug, project_id=project_id, pk=pk)


class EpicDetailListEndpoint(EpicsOnly, IssueDetailEndpoint):
    pass


class EpicListEndpoint(EpicsOnly, IssueListEndpoint):
    pass


# shortcut: total_results and next_cursor still count every work item (upstream builds base_queryset
# inline); the web never calls v2/epics/, fix it with Task 3's guard if it starts to.
class EpicPaginatedViewSet(EpicsOnly, IssuePaginatedViewSet):
    pass


class EpicArchiveViewSet(IssueArchiveViewSet):
    def get_queryset(self):
        # Upstream's queryset excludes epics.
        return Issue.objects.filter(
            type__is_epic=True,
            archived_at__isnull=False,
            project_id=self.kwargs.get("project_id"),
            workspace__slug=self.kwargs.get("slug"),
        )


# web filter value -> upstream one; other values fall through to the merged history
EPIC_ACTIVITY_TYPES = {"epic-property": "issue-property", "epic-comment": "issue-comment"}


class EpicActivityEndpoint(IssueActivityEndpoint):
    def get(self, request, slug, project_id, issue_id):
        activity_type = request.GET.get("activity_type")
        if activity_type in EPIC_ACTIVITY_TYPES:
            query = request.GET.copy()
            query["activity_type"] = EPIC_ACTIVITY_TYPES[activity_type]
            request._request.GET = query
        return super().get(request, slug=slug, project_id=project_id, issue_id=issue_id)


class EpicIssuesEndpoint(SubIssuesEndpoint):
    # Upstream's ProjectEntityPermission has already run when post is called.
    def post(self, request, slug, project_id, issue_id):
        if Issue.objects.filter(pk__in=request.data.get("sub_issue_ids", []), type__is_epic=True).exists():
            return Response(EPIC_PARENT_ERROR, status=status.HTTP_400_BAD_REQUEST)
        return super().post(request, slug=slug, project_id=project_id, issue_id=issue_id)
