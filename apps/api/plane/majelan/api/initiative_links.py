# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.api.serializers import IssueSerializer, ProjectSerializer
from plane.api.views.base import BaseAPIView
from plane.app.permissions import allow_permission
from plane.majelan.models import Initiative, InitiativeProject, InitiativeWorkItem
from plane.majelan.visibility import visible_issues, visible_projects

from .initiatives import READERS, WRITERS


class InitiativeLinksEndpoint(BaseAPIView):
    """Links between an initiative and objects; subclasses set the table and the body key."""

    link_model = None
    field = None
    body_key = None
    serializer_class = None
    page_kwargs = {}

    def targets(self, request, slug):
        raise NotImplementedError

    def serialize(self, objects):
        return self.serializer_class(objects, many=True, fields=self.fields, expand=self.expand).data

    def requested_ids(self, request):
        ids = request.data.get(self.body_key) if isinstance(request.data, dict) else None
        if isinstance(ids, list) and ids and all(isinstance(i, str) for i in ids):
            return set(ids)
        return None

    @allow_permission(READERS, level="WORKSPACE")
    def get(self, request, slug, initiative_id):
        initiative = Initiative.objects.get(workspace__slug=slug, pk=initiative_id)
        linked = self.link_model.objects.filter(initiative=initiative).values(self.field)
        return self.paginate(
            request=request,
            queryset=self.targets(request, slug).filter(id__in=linked).order_by("-created_at"),
            on_results=self.serialize,
            **self.page_kwargs,
        )

    @allow_permission(WRITERS, level="WORKSPACE")
    def post(self, request, slug, initiative_id):
        initiative = Initiative.objects.get(workspace__slug=slug, pk=initiative_id)
        ids = self.requested_ids(request)
        # Checked as a whole before any write: one refused id links nothing.
        objects = list(self.targets(request, slug).filter(id__in=ids)) if ids else []
        if not ids or len(objects) != len(ids):
            return Response(
                {"error": f"{self.body_key} must be a non-empty list of ids you can see in this workspace"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # Already-linked pairs hit the partial unique constraint and are skipped.
        self.link_model.objects.bulk_create(
            [self.link_model(initiative=initiative, created_by=request.user, **{self.field: o}) for o in objects],
            ignore_conflicts=True,
        )
        return Response(self.serialize(objects), status=status.HTTP_200_OK)

    @allow_permission(WRITERS, level="WORKSPACE")
    def delete(self, request, slug, initiative_id):
        initiative = Initiative.objects.get(workspace__slug=slug, pk=initiative_id)
        ids = self.requested_ids(request)
        # The MCP deletes before every add: a missing body or unlinked ids are not an error.
        if ids:
            self.link_model.objects.filter(initiative=initiative, **{f"{self.field}_id__in": ids}).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InitiativeProjectsEndpoint(InitiativeLinksEndpoint):
    link_model = InitiativeProject
    field = "project"
    body_key = "project_ids"
    serializer_class = ProjectSerializer

    def targets(self, request, slug):
        return visible_projects(request.user, slug)


class InitiativeWorkItemsEndpoint(InitiativeLinksEndpoint):
    link_model = InitiativeWorkItem
    field = "issue"
    body_key = "work_item_ids"
    serializer_class = IssueSerializer
    page_kwargs = {"default_per_page": 20}
    epics_only = False

    def targets(self, request, slug):
        issues = visible_issues(request.user, slug)
        return issues.filter(type__is_epic=True) if self.epics_only else issues
