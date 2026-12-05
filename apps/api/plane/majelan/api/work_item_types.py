# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

from plane.api.views.base import BaseAPIView
from plane.app.permissions import ROLE, ProjectEntityPermission, allow_permission
from plane.db.models import Issue, IssueType, Project
from plane.db.models.issue_type import ProjectIssueType
from plane.majelan.epic_type import EPIC_TYPE_NAME, disable_epics, ensure_epic_type

from .features import BODY_ERROR
from .serializers import WorkItemTypeSerializer


def is_epic_name(data):
    return isinstance(data, dict) and isinstance(data.get("name"), str) and data["name"].strip() == EPIC_TYPE_NAME


def project_types(slug, project_id):
    return IssueType.objects.filter(
        workspace__slug=slug,
        project_issue_types__project_id=project_id,
        project_issue_types__deleted_at__isnull=True,
    ).order_by("created_at")


class WorkItemTypeListCreateEndpoint(BaseAPIView):
    permission_classes = [ProjectEntityPermission]

    def get(self, request, slug, project_id):
        return Response(WorkItemTypeSerializer(project_types(slug, project_id), many=True).data)

    def post(self, request, slug, project_id):
        project = Project.objects.get(workspace__slug=slug, pk=project_id)
        # The MCP creates "Epic" itself when epics are off: hand back the one epic type.
        if is_epic_name(request.data):
            return self.enable_epics(request, slug=slug, project_id=project_id, project=project)
        serializer = WorkItemTypeSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            issue_type = serializer.save(workspace_id=project.workspace_id)
            ProjectIssueType.objects.create(project=project, workspace_id=project.workspace_id, issue_type=issue_type)
        return Response(WorkItemTypeSerializer(issue_type).data, status=status.HTTP_201_CREATED)

    # Turning epics on is admin-only, as in the project features PATCH.
    @allow_permission([ROLE.ADMIN])
    def enable_epics(self, request, slug, project_id, project):
        return Response(WorkItemTypeSerializer(ensure_epic_type(project)).data, status=status.HTTP_201_CREATED)


class WorkItemTypeDetailEndpoint(BaseAPIView):
    permission_classes = [ProjectEntityPermission]

    def get(self, request, slug, project_id, type_id):
        return Response(WorkItemTypeSerializer(project_types(slug, project_id).get(pk=type_id)).data)

    def patch(self, request, slug, project_id, type_id):
        issue_type = project_types(slug, project_id).get(pk=type_id)
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        if issue_type.is_epic:
            if (
                request.data.get("is_epic", True) is not True
                or request.data.get("is_default", False) is not False
                or request.data.get("is_active", True) is not True
                or ("name" in request.data and not is_epic_name(request.data))
            ):
                return Response(
                    {"error": "The epic type cannot be renamed, unflagged, made default or deactivated"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        elif is_epic_name(request.data):
            return Response(
                {"error": f"{EPIC_TYPE_NAME} is reserved for the epic type"}, status=status.HTTP_400_BAD_REQUEST
            )
        serializer = WorkItemTypeSerializer(issue_type, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, slug, project_id, type_id):
        issue_type = project_types(slug, project_id).get(pk=type_id)
        project = Project.objects.get(workspace__slug=slug, pk=project_id)
        if issue_type.is_epic:
            return self.delete_epic_type(request, slug=slug, project_id=project_id, project=project)
        # Issue.objects: archived and draft work items still use the type.
        if Issue.objects.filter(project=project, type=issue_type).exists():
            return Response(
                {"error": "Move this type's work items to another type first"}, status=status.HTTP_400_BAD_REQUEST
            )
        # Queryset deletes, as in disable_epics: a plain soft delete.
        ProjectIssueType.objects.filter(project=project, issue_type=issue_type).delete()
        IssueType.objects.filter(id=issue_type.id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # Turning epics off is admin-only, as in the project features PATCH.
    @allow_permission([ROLE.ADMIN])
    def delete_epic_type(self, request, slug, project_id, project):
        if not disable_epics(project):
            return Response(
                {"error": "Convert or delete this project's epics before deleting the epic type"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
