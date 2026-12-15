# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.utils import timezone
from rest_framework import status

from plane.db.models import Label, Page, User
from plane.majelan.pages.models import PageCategory, PageCategoryPage
from plane.tests.contract.app.majelan.test_github_endpoints import client_for
from plane.tests.contract.app.majelan.test_page_status_endpoints import make_page

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

P = "/api/workspaces/{slug}/projects/{pid}/"


def list_url(project):
    return P.format(slug=project.workspace.slug, pid=project.id) + "page-categories/"


def page_url(page, project):
    return P.format(slug=project.workspace.slug, pid=project.id) + f"pages/{page.id}/category/"


def test_admin_creates_a_category_and_a_member_files_a_page_under_it(session_client, project, create_user):
    response = session_client.post(list_url(project), {"name": " Plans "}, format="json")
    assert response.status_code == status.HTTP_201_CREATED
    category_id = response.data["id"]
    page = make_page("Q1 plan", create_user, project)
    member = client_for(project, 15, "member")

    response = member.put(page_url(page, project), {"category_id": category_id}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert session_client.get(list_url(project)).data == [
        {"id": category_id, "name": "Plans", "pages": [{"id": str(page.id), "name": "Q1 plan"}]}
    ]
    # One category per page: a second PUT replaces it, null clears it
    other = session_client.post(list_url(project), {"name": "Notes"}, format="json").data["id"]
    member.put(page_url(page, project), {"category_id": other}, format="json")
    assert str(PageCategoryPage.objects.get(page=page).category_id) == other
    member.put(page_url(page, project), {"category_id": None}, format="json")
    assert not PageCategoryPage.objects.filter(page=page).exists()


def test_only_admins_manage_the_list(project):
    member = client_for(project, 15, "member")
    assert member.post(list_url(project), {"name": "Plans"}, format="json").status_code == status.HTTP_403_FORBIDDEN
    category = PageCategory.objects.create(project=project, workspace=project.workspace, name="Plans")
    response = member.delete(list_url(project) + f"{category.id}/")
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_duplicate_and_invalid_names_are_refused(session_client, project):
    assert session_client.post(list_url(project), {"name": "Plans"}, format="json").status_code == 201
    for name in ("plans", "", "   ", None, "x" * 256):
        response = session_client.post(list_url(project), {"name": name}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_deleting_a_category_leaves_its_pages_uncategorized(session_client, project, create_user):
    category = PageCategory.objects.create(project=project, workspace=project.workspace, name="Plans")
    page = make_page("Q1 plan", create_user, project)
    PageCategoryPage.objects.create(page=page, category=category)

    response = session_client.delete(list_url(project) + f"{category.id}/")

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert Page.objects.filter(pk=page.pk).exists()
    assert not PageCategoryPage.all_objects.filter(page=page).exists()
    assert session_client.get(list_url(project)).data == []


def test_tree_hides_private_pages_of_others_and_archived_pages(session_client, project, create_user):
    category = PageCategory.objects.create(project=project, workspace=project.workspace, name="Plans")
    client_for(project, 15, "other")
    other_user = User.objects.get(username="other")
    mine = make_page("Mine", create_user, project, access=Page.PRIVATE_ACCESS)
    theirs = make_page("Theirs", other_user, project, access=Page.PRIVATE_ACCESS)
    archived = make_page("Old", create_user, project, archived_at=timezone.now())
    for page in (mine, theirs, archived):
        PageCategoryPage.objects.create(page=page, category=category)

    pages = session_client.get(list_url(project)).data[0]["pages"]

    assert pages == [{"id": str(mine.id), "name": "Mine"}]
    # Nor can anyone file a page they cannot open
    response = session_client.put(page_url(theirs, project), {"category_id": str(category.id)}, format="json")
    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_category_of_another_project_or_bad_id_is_refused(session_client, project, other_project, create_user):
    foreign = PageCategory.objects.create(project=other_project, workspace=other_project.workspace, name="Plans")
    page = make_page("Q1 plan", create_user, project)
    for category_id in (str(foreign.id), "not-a-uuid"):
        response = session_client.put(page_url(page, project), {"category_id": category_id}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_locked_page_keeps_its_category(session_client, project, create_user):
    category = PageCategory.objects.create(project=project, workspace=project.workspace, name="Plans")
    page = make_page("Q1 plan", create_user, project, is_locked=True)
    response = session_client.put(page_url(page, project), {"category_id": str(category.id)}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_tags_are_the_page_labels_written_through_the_page_patch(session_client, project, create_user):
    # The web's PageTagsControl relies on upstream's PATCH saving `labels` (not `label_ids`)
    label = Label.objects.create(project=project, workspace=project.workspace, name="Roadmap")
    page = make_page("Q1 plan", create_user, project)
    url = P.format(slug=project.workspace.slug, pid=project.id) + f"pages/{page.id}/"

    response = session_client.patch(url, {"labels": [str(label.id)]}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert list(page.labels.values_list("id", flat=True)) == [label.id]
