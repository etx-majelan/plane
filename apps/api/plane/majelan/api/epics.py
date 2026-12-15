# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import F, OuterRef, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from plane.api.serializers import IssueSerializer
from plane.api.views.base import BaseAPIView
from plane.api.views.issue import IssueDetailAPIEndpoint, is_restricted_guest
from plane.app.permissions import ProjectEntityPermission
from plane.bgtasks.issue_activities_task import issue_activity
from plane.bgtasks.webhook_task import model_activity
from plane.db.models import Issue, IssueActivity, Project
from plane.majelan import epic_month
from plane.majelan.epic_type import epic_queryset, get_epic_type
from plane.utils.host import base_host
from plane.utils.serializers import writable_data

from .features import BODY_ERROR
from .serializers import EpicChildSerializer, EpicSerializer

# SDK write key -> upstream IssueSerializer key
SDK_KEYS = {"state_id": "state", "parent_id": "parent", "assignee_ids": "assignees", "label_ids": "labels"}


def epics(slug, project_id):
    return Issue.issue_objects.filter(workspace__slug=slug, project_id=project_id, type__is_epic=True)


def project_epic(slug, project_id, epic_id):
    # Archived and draft epics included, as upstream PATCH and DELETE use Issue.objects.
    return epic_queryset(Project.objects.get(workspace__slug=slug, pk=project_id)).get(pk=epic_id)


def visible(request, slug, project_id, issues):
    # Restricted guests only see the work items they created, as in upstream lists.
    if is_restricted_guest(request.user.id, project_id, slug):
        return issues.filter(created_by=request.user)
    return issues


def epic_data(data, epic_type):
    data = dict(data)
    for sdk_key, key in SDK_KEYS.items():
        if sdk_key in data:
            data[key] = data.pop(sdk_key)
    data.pop("type", None)
    data["type_id"] = str(epic_type.id)
    return data


def track(request, slug, project_id, issue_id, data, current_instance):
    track_as(
        str(request.user.id),
        base_host(request=request, is_app=True),
        slug,
        project_id,
        issue_id,
        data,
        current_instance,
    )


def track_as(actor_id, origin, slug, project_id, issue_id, data, current_instance, subscriber=True):
    """History rows and outgoing webhooks for a change, without a request (the GitHub integration's bot)"""
    activity_type = "issue.activity.updated" if current_instance else "issue.activity.created"
    issue_activity.delay(
        type=activity_type,
        requested_data=json.dumps(data, cls=DjangoJSONEncoder),
        actor_id=actor_id,
        issue_id=str(issue_id),
        project_id=str(project_id),
        current_instance=current_instance,
        epoch=int(timezone.now().timestamp()),
        notification=True,
        subscriber=subscriber,
        origin=origin,
    )
    model_activity.delay(
        model_name="issue",
        model_id=str(issue_id),
        requested_data=data,
        current_instance=current_instance,
        actor_id=actor_id,
        slug=slug,
        origin=origin,
    )


def unparent_children(request, project_id, epic_id):
    # Before the delete: its related-objects task would soft-delete the children through Issue.parent.
    children = list(Issue.objects.filter(parent_id=epic_id).values_list("id", flat=True))
    Issue.objects.filter(id__in=children).update(parent=None)
    for child_id in children:
        issue_activity.delay(
            type="issue.activity.updated",
            requested_data=json.dumps({"parent": None}),
            actor_id=str(request.user.id),
            issue_id=str(child_id),
            project_id=str(project_id),
            current_instance=json.dumps({"parent": str(epic_id)}),
            epoch=int(timezone.now().timestamp()),
            notification=True,
            origin=base_host(request=request, is_app=True),
        )


class EpicListCreateEndpoint(BaseAPIView):
    permission_classes = [ProjectEntityPermission]

    def get(self, request, slug, project_id):
        return self.paginate(
            request=request,
            queryset=visible(request, slug, project_id, epics(slug, project_id)).order_by("-created_at"),
            on_results=lambda issues: EpicSerializer(
                issues,
                many=True,
                fields=self.fields,
                expand=self.expand,
                context={"target_months": epic_month.months([issue.id for issue in issues])},
            ).data,
        )

    def post(self, request, slug, project_id):
        project = Project.objects.get(workspace__slug=slug, pk=project_id)
        epic_type = get_epic_type(project)
        if epic_type is None:
            return Response(
                {
                    "error": "Epics are disabled for this project; enable them with PATCH "
                    f'/api/v1/workspaces/{slug}/projects/{project_id}/features/ {{"epics": true}}'
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        data = epic_data(request.data, epic_type)
        serializer = EpicSerializer(
            data=data,
            context={
                "project_id": project_id,
                "workspace_id": project.workspace_id,
                "default_assignee_id": project.default_assignee_id,
            },
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        track(request, slug, project_id, serializer.data["id"], data, None)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


# Subclassed for upstream's delete (admin or creator only).
class EpicDetailEndpoint(IssueDetailAPIEndpoint):
    def get(self, request, slug, project_id, epic_id):
        epic = visible(request, slug, project_id, epics(slug, project_id)).get(pk=epic_id)
        return Response(EpicSerializer(epic, fields=self.fields, expand=self.expand).data)

    def patch(self, request, slug, project_id, epic_id):
        epic = project_epic(slug, project_id, epic_id)
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        current_instance = json.dumps(IssueSerializer(epic).data, cls=DjangoJSONEncoder)
        # type_id forced: an epic is not turned into a plain work item through this endpoint.
        data = epic_data(request.data, epic.type)
        serializer = EpicSerializer(
            epic, data=data, context={"project_id": project_id, "workspace_id": epic.workspace_id}, partial=True
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        track(request, slug, project_id, epic.id, writable_data(serializer, data), current_instance)
        return Response(serializer.data)

    def delete(self, request, slug, project_id, epic_id):
        # 404 for a plain work item; upstream's delete un-parents the epic's children.
        project_epic(slug, project_id, epic_id)
        return super().delete(request, slug, project_id, pk=epic_id)


class EpicIssuesEndpoint(BaseAPIView):
    permission_classes = [ProjectEntityPermission]

    def get(self, request, slug, project_id, epic_id):
        epic = visible(request, slug, project_id, epics(slug, project_id)).get(pk=epic_id)
        last_activity = IssueActivity.objects.filter(issue=OuterRef("id")).order_by("-created_at").values("created_at")
        children = (
            Issue.issue_objects.filter(workspace__slug=slug, project_id=project_id, parent=epic)
            .annotate(last_activity_at=Coalesce(Subquery(last_activity[:1]), F("updated_at")))
            .order_by("-created_at")
        )
        return self.paginate(
            request=request,
            queryset=visible(request, slug, project_id, children),
            on_results=lambda issues: EpicChildSerializer(
                issues, many=True, fields=self.fields, expand=self.expand
            ).data,
        )

    def post(self, request, slug, project_id, epic_id):
        epic = epics(slug, project_id).get(pk=epic_id)
        ids = request.data.get("work_item_ids") if isinstance(request.data, dict) else None
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            return Response(
                {"error": "work_item_ids must be a non-empty list of work item ids"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ids = set(ids)
        # Checked as a whole before any write: one refused id leaves every work item unchanged.
        children = list(
            Issue.issue_objects.filter(workspace__slug=slug, project_id=project_id, id__in=ids).exclude(
                type__is_epic=True
            )
        )
        if len(children) != len(ids):
            return Response(
                {"error": "work_item_ids must be work items of this project that are not epics"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        previous_parents = {child.id: child.parent_id for child in children}
        for child in children:
            child.parent = epic
        Issue.objects.bulk_update(children, ["parent"], batch_size=10)
        for child in children:
            issue_activity.delay(
                type="issue.activity.updated",
                requested_data=json.dumps({"parent": str(epic.id)}),
                actor_id=str(request.user.id),
                issue_id=str(child.id),
                project_id=str(project_id),
                current_instance=json.dumps({"parent": previous_parents[child.id]}, cls=DjangoJSONEncoder),
                epoch=int(timezone.now().timestamp()),
                notification=True,
                origin=base_host(request=request, is_app=True),
            )
        return Response(IssueSerializer(children, many=True).data, status=status.HTTP_200_OK)
