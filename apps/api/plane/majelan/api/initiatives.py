# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.api.views.base import BaseAPIView
from plane.app.permissions import ROLE, allow_permission
from plane.db.models import Workspace
from plane.majelan.models import Initiative, InitiativeWorkItem
from plane.majelan.visibility import visible_issues

from .features import BODY_ERROR
from .serializers import InitiativeSerializer

READERS = [ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST]
WRITERS = [ROLE.ADMIN, ROLE.MEMBER]


def serializer_context(request, slug, workspace_id):
    return {"user": request.user, "slug": slug, "workspace_id": workspace_id}


class InitiativeListCreateEndpoint(BaseAPIView):
    @allow_permission(READERS, level="WORKSPACE")
    def get(self, request, slug):
        initiatives = Initiative.objects.filter(workspace__slug=slug)
        external_id = request.GET.get("external_id")
        external_source = request.GET.get("external_source")
        if bool(external_id) != bool(external_source):
            return Response(
                {"error": "external_source and external_id must be given together"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if external_id and external_source:
            initiatives = initiatives.filter(external_id=external_id, external_source=external_source)
        work_item = request.GET.get("work_item")
        if work_item:
            # An item the caller cannot see matches no initiative.
            links = InitiativeWorkItem.objects.filter(issue__in=visible_issues(request.user, slug).filter(pk=work_item))
            initiatives = initiatives.filter(id__in=links.values("initiative_id"))
        context = serializer_context(request, slug, None)
        return self.paginate(
            request=request,
            queryset=initiatives.order_by("-created_at"),
            on_results=lambda results: InitiativeSerializer(
                results, many=True, context=context, fields=self.fields, expand=self.expand
            ).data,
        )

    @allow_permission(WRITERS, level="WORKSPACE")
    def post(self, request, slug):
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        workspace = Workspace.objects.get(slug=slug)
        serializer = InitiativeSerializer(data=request.data, context=serializer_context(request, slug, workspace.id))
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save(workspace=workspace)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class InitiativeDetailEndpoint(BaseAPIView):
    @allow_permission(READERS, level="WORKSPACE")
    def get(self, request, slug, initiative_id):
        initiative = Initiative.objects.get(workspace__slug=slug, pk=initiative_id)
        serializer = InitiativeSerializer(
            initiative,
            context=serializer_context(request, slug, initiative.workspace_id),
            fields=self.fields,
            expand=self.expand,
        )
        return Response(serializer.data)

    @allow_permission(WRITERS, level="WORKSPACE")
    def patch(self, request, slug, initiative_id):
        initiative = Initiative.objects.get(workspace__slug=slug, pk=initiative_id)
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        serializer = InitiativeSerializer(
            initiative,
            data=request.data,
            partial=True,
            context=serializer_context(request, slug, initiative.workspace_id),
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data)

    @allow_permission(WRITERS, level="WORKSPACE")
    def delete(self, request, slug, initiative_id):
        Initiative.objects.get(workspace__slug=slug, pk=initiative_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
