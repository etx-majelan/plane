# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Project
from plane.majelan.github.views import bad_request
from plane.majelan.pages import work_items
from plane.majelan.pages.views import PageStatusEndpoint


class PageWorkItemsEndpoint(BaseAPIView):
    """The work items an AI agent proposes from an Approved page: GET the run and its proposals, POST starts a run"""

    page = PageStatusEndpoint.page

    def answer(self, request, slug, project_id, page_id, action):
        page = self.page(request, slug, project_id, page_id)
        if page is None:
            return Response({"error": "Page not found"}, status=status.HTTP_404_NOT_FOUND)
        project = Project.objects.select_related("workspace").get(pk=project_id, workspace__slug=slug)
        try:
            return Response(action(project, page))
        except work_items.WorkItemsError as error:
            return bad_request(str(error))

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id, page_id):
        return self.answer(request, slug, project_id, page_id, work_items.refresh)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def post(self, request, slug, project_id, page_id):
        return self.answer(request, slug, project_id, page_id, work_items.start)


class PageWorkItemsAcceptEndpoint(PageWorkItemsEndpoint):
    http_method_names = ["post"]

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def post(self, request, slug, project_id, page_id):
        data = request.data if isinstance(request.data, dict) else {}
        indices = data.get("indices")
        if not isinstance(indices, list) or not indices:
            return bad_request("indices is a list of proposal positions")
        return self.answer(
            request,
            slug,
            project_id,
            page_id,
            lambda project, page: work_items.accept(project, page, request.user, data.get("attempt"), indices),
        )
