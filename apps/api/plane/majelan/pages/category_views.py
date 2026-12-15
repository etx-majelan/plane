# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Page categories of a project (INFRA-130): the list, the pages under each, and a page's category"""

from uuid import UUID

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Project
from plane.majelan.github.views import bad_request
from plane.majelan.pages.models import PageCategory, PageCategoryPage
from plane.majelan.pages.views import visible_pages


def categories_detail(user, project_id) -> list[dict]:
    """Every category of the project with the pages the user can open in it (archived pages left out)"""
    pages: dict[str, list[dict]] = {}
    links = (
        PageCategoryPage.objects.filter(
            category__project_id=project_id,
            page__in=visible_pages(user, project_id).filter(archived_at__isnull=True),
        )
        .select_related("page")
        .order_by("page__name")
    )
    for link in links:
        pages.setdefault(str(link.category_id), []).append({"id": str(link.page_id), "name": link.page.name})
    return [
        {"id": str(category.id), "name": category.name, "pages": pages.get(str(category.id), [])}
        for category in PageCategory.objects.filter(project_id=project_id)
    ]


class PageCategoriesEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST])
    def get(self, request, slug, project_id):
        return Response(categories_detail(request.user, project_id))

    # Admins manage the list, as for project labels
    @allow_permission([ROLE.ADMIN])
    def post(self, request, slug, project_id):
        name = request.data.get("name") if isinstance(request.data, dict) else None
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 255:
            return bad_request("name is a non-empty string of at most 255 characters")
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        if PageCategory.objects.filter(project=project, name__iexact=name.strip()).exists():
            return bad_request("A category with this name already exists")
        try:
            with transaction.atomic():
                category = PageCategory.objects.create(
                    project=project, workspace_id=project.workspace_id, name=name.strip()
                )
        except IntegrityError:
            return bad_request("A category with this name already exists")
        return Response({"id": str(category.id), "name": category.name, "pages": []}, status=status.HTTP_201_CREATED)


class PageCategoryEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN])
    def delete(self, request, slug, project_id, category_id):
        # Hard delete: its pages lose the category through the cascade
        PageCategory.objects.filter(pk=category_id, project_id=project_id, workspace__slug=slug).delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PageCategoryOfPageEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def put(self, request, slug, project_id, page_id):
        page = visible_pages(request.user, project_id).filter(pk=page_id, workspace__slug=slug).first()
        if page is None:
            return Response({"error": "Page not found"}, status=status.HTTP_404_NOT_FOUND)
        if page.is_locked:
            return bad_request("Page is locked")
        category_id = request.data.get("category_id") if isinstance(request.data, dict) else None
        category = None
        if category_id is not None:
            try:
                category = PageCategory.objects.filter(pk=UUID(str(category_id)), project_id=project_id).first()
            except ValueError:
                category = None
            if category is None:
                return bad_request("category_id is a category of this project, or null")
        PageCategoryPage.objects.filter(page=page).delete(soft=False)
        if category is not None:
            PageCategoryPage.objects.create(page=page, category=category)
        return Response({"category_id": str(category.id) if category else None})
