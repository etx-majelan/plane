# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import IntegrityError, transaction
from django.db.models import Max
from rest_framework import serializers, status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import State, Workspace
from plane.majelan.models import WorkspaceState
from plane.majelan.workflow_rules import projects_using
from plane.majelan.workspace_automations import references
from plane.majelan.workspace_states import GROUPS, Conflict, has_items, set_default, sync_workspace
from plane.utils.cache import invalidate_cache

# Upstream caches the workspace state list; every template write changes project states.
CACHED_LIST = {"path": "workspaces/:slug/states/", "url_params": True, "user": False}
DUPLICATE = {"name": "The state name is already taken"}


class WorkspaceStateSerializer(serializers.ModelSerializer):
    group = serializers.ChoiceField(choices=GROUPS)

    class Meta:
        model = WorkspaceState
        fields = ["id", "name", "description", "color", "group", "sequence", "default", "workspace_id"]
        read_only_fields = ["id", "default", "workspace_id"]


def conflict(error: Conflict):
    return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)


class WorkspaceStatesEndpoint(BaseAPIView):
    """The workspace state template; an empty list means projects manage their own states"""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST], level="WORKSPACE")
    def get(self, request, slug):
        return Response(WorkspaceStateSerializer(WorkspaceState.objects.filter(workspace__slug=slug), many=True).data)

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    @invalidate_cache(**CACHED_LIST)
    def post(self, request, slug):
        workspace = Workspace.objects.get(slug=slug)
        serializer = WorkspaceStateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                # The first template state becomes the default, as each project needs one
                templates = WorkspaceState.objects.filter(workspace=workspace)
                first = not templates.exists()
                extra = {}
                if "sequence" not in request.data:
                    # As upstream State.save(): a new state goes last
                    last = templates.aggregate(m=Max("sequence"))["m"] or 0
                    extra["sequence"] = last + 15000
                template = serializer.save(workspace=workspace, default=first, **extra)
                sync_workspace(workspace, [template])
        except IntegrityError:
            return Response(DUPLICATE, status=status.HTTP_400_BAD_REQUEST)
        except Conflict as error:
            return conflict(error)
        return Response(WorkspaceStateSerializer(template).data, status=status.HTTP_201_CREATED)


class WorkspaceStateEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    @invalidate_cache(**CACHED_LIST)
    def patch(self, request, slug, state_id):
        template = WorkspaceState.objects.get(workspace__slug=slug, pk=state_id)
        serializer = WorkspaceStateSerializer(template, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                template = serializer.save()
                sync_workspace(template.workspace, [template])
                if request.data.get("default") is True and not template.default:
                    WorkspaceState.objects.filter(workspace=template.workspace).update(default=False)
                    WorkspaceState.objects.filter(pk=template.pk).update(default=True)
                    template.default = True
                    for link in template.links.select_related("project"):
                        set_default(link.project)
        except IntegrityError:
            return Response(DUPLICATE, status=status.HTTP_400_BAD_REQUEST)
        except Conflict as error:
            return conflict(error)
        return Response(WorkspaceStateSerializer(template).data)

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    @invalidate_cache(**CACHED_LIST)
    def delete(self, request, slug, state_id):
        template = WorkspaceState.objects.get(workspace__slug=slug, pk=state_id)
        if template.default:
            return Response({"error": "Default state cannot be deleted"}, status=status.HTTP_400_BAD_REQUEST)
        if references(template):
            return Response(
                {"error": "The state is used by the workspace automations, change them first"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        states = State.objects.filter(majelan_template_link__template=template)
        if projects := projects_using(states.values_list("id", flat=True)):
            return Response(
                {"error": f"The state is used by workflow rules, change them first: {', '.join(projects)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if has_items(states):
            return Response(
                {"error": "The state is not empty, only empty states can be deleted"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            ids = list(states.values_list("id", flat=True))
            template.links.all().delete(soft=False)
            for state in State.objects.filter(pk__in=ids):
                state.delete()
            template.delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)
