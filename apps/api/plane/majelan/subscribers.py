# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""v1 route listing a work item's subscribers, so Kiln can show the item to the people who follow it."""

from django.urls import path
from rest_framework import status
from rest_framework.response import Response

from plane.api.views.base import BaseAPIView
from plane.api.views.issue import guest_cannot_view_issue
from plane.app.permissions import ProjectEntityPermission
from plane.db.models import Issue, IssueSubscriber, WorkspaceMember
from plane.utils.permissions import ROLE


class WorkItemSubscribersEndpoint(BaseAPIView):
    permission_classes = [ProjectEntityPermission]
    use_read_replica = True

    def get(self, request, slug, project_id, issue_id):
        issue = Issue.objects.get(workspace__slug=slug, project_id=project_id, pk=issue_id)
        if guest_cannot_view_issue(request.user.id, issue, slug):
            raise Issue.DoesNotExist()
        # Workspace guests get no email addresses, as in api/views/member.py member_fields.
        if not WorkspaceMember.objects.filter(
            workspace__slug=slug, member=request.user, is_active=True, role__gt=ROLE.GUEST.value
        ).exists():
            return Response([], status=status.HTTP_200_OK)
        emails = (
            IssueSubscriber.objects.filter(issue_id=issue.id, subscriber__is_active=True)
            .order_by("created_at")
            .values_list("subscriber__email", flat=True)
        )
        return Response([{"email": e} for e in emails], status=status.HTTP_200_OK)


urlpatterns = [
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/work-items/<uuid:issue_id>/subscribers/",
        WorkItemSubscribersEndpoint.as_view(http_method_names=["get"]),
        name="majelan-work-item-subscribers",
    ),
]
