# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.api.views.base import BaseAPIView
from plane.app.permissions import allow_permission
from plane.db.models import Workspace
from plane.majelan.models import InitiativeLabel, InitiativeLabelAssociation

from .features import BODY_ERROR
from .initiative_links import InitiativeLinksEndpoint
from .initiatives import READERS, WRITERS
from .serializers import InitiativeLabelSerializer


class InitiativeLabelListCreateEndpoint(BaseAPIView):
    @allow_permission(READERS, level="WORKSPACE")
    def get(self, request, slug):
        return self.paginate(
            request=request,
            queryset=InitiativeLabel.objects.filter(workspace__slug=slug).order_by("sort_order", "-created_at"),
            on_results=lambda results: InitiativeLabelSerializer(
                results, many=True, fields=self.fields, expand=self.expand
            ).data,
        )

    @allow_permission(WRITERS, level="WORKSPACE")
    def post(self, request, slug):
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        workspace = Workspace.objects.get(slug=slug)
        serializer = InitiativeLabelSerializer(data=request.data, context={"workspace_id": workspace.id})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save(workspace=workspace)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class InitiativeLabelDetailEndpoint(BaseAPIView):
    @allow_permission(READERS, level="WORKSPACE")
    def get(self, request, slug, label_id):
        label = InitiativeLabel.objects.get(workspace__slug=slug, pk=label_id)
        return Response(InitiativeLabelSerializer(label, fields=self.fields, expand=self.expand).data)

    @allow_permission(WRITERS, level="WORKSPACE")
    def patch(self, request, slug, label_id):
        label = InitiativeLabel.objects.get(workspace__slug=slug, pk=label_id)
        if not isinstance(request.data, dict):
            return Response(BODY_ERROR, status=status.HTTP_400_BAD_REQUEST)
        serializer = InitiativeLabelSerializer(label, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data)

    @allow_permission(WRITERS, level="WORKSPACE")
    def delete(self, request, slug, label_id):
        label = InitiativeLabel.objects.get(workspace__slug=slug, pk=label_id)
        InitiativeLabelAssociation.objects.filter(label=label).delete()
        label.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InitiativeLabelsEndpoint(InitiativeLinksEndpoint):
    link_model = InitiativeLabelAssociation
    field = "label"
    body_key = "label_ids"
    serializer_class = InitiativeLabelSerializer

    def targets(self, request, slug):
        return InitiativeLabel.objects.filter(workspace__slug=slug)
