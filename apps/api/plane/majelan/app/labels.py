# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import IntegrityError
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.serializers import LabelSerializer
from plane.app.views.base import BaseAPIView
from plane.db.models import Label, Workspace
from plane.utils.cache import invalidate_cache

# Workspace labels are listed by upstream GET workspaces/<slug>/labels/, cached there.
CACHED_LIST = {"path": "/api/workspaces/:slug/labels/", "url_params": True, "user": False, "multiple": True}
DUPLICATE = {"name": ["LABEL_NAME_ALREADY_EXISTS"]}


class WorkspaceLabelsEndpoint(BaseAPIView):
    """Workspace labels (project NULL): usable in every project, managed by workspace admins."""

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    @invalidate_cache(**CACHED_LIST)
    def post(self, request, slug):
        workspace = Workspace.objects.get(slug=slug)
        serializer = LabelSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        try:
            serializer.save(workspace=workspace, project=None)
        except IntegrityError:
            return Response(DUPLICATE, status=status.HTTP_400_BAD_REQUEST)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class WorkspaceLabelEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    @invalidate_cache(**CACHED_LIST)
    def patch(self, request, slug, label_id):
        label = Label.objects.get(workspace__slug=slug, project__isnull=True, pk=label_id)
        serializer = LabelSerializer(label, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        try:
            serializer.save()
        except IntegrityError:
            return Response(DUPLICATE, status=status.HTTP_400_BAD_REQUEST)
        return Response(serializer.data)

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    @invalidate_cache(**CACHED_LIST)
    def delete(self, request, slug, label_id):
        Label.objects.get(workspace__slug=slug, project__isnull=True, pk=label_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
