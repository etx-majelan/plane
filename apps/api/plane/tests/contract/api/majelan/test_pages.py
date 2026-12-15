# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import base64
from unittest import mock

import pytest
import requests
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import Page, ProjectMember, ProjectPage, User, WorkspaceMember
from plane.db.models.api import APIToken

BODY = '<p class="editor-paragraph-block">Hello</p>'
NEW_HTML = '<p class="editor-paragraph-block">New</p>'


def pages_url(project, page=None, scope="project", action=""):
    base = f"/api/v1/workspaces/{project.workspace.slug}/"
    if scope == "project":
        base += f"projects/{project.id}/"
    return f"{base}pages/" + (f"{page.id}/" if page else "") + action


def make_page(project, owner, **fields):
    fields = {"name": "Page", "description_html": BODY, **fields}
    page = Page.objects.create(workspace=project.workspace, owned_by=owner, **fields)
    ProjectPage.objects.create(page=page, project=project, workspace=project.workspace)
    return page


@pytest.fixture(autouse=True)
def celery(mock_celery):
    return mock_celery


@pytest.fixture
def live(settings):
    """The live server: answers the new document for a page-content call, 204 for a publish"""
    settings.LIVE_URL = "http://live:3000/live"
    settings.LIVE_SERVER_SECRET_KEY = "secret"

    def answer(url, json, **kwargs):
        response = mock.Mock(spec=requests.Response)
        response.json.return_value = {
            "description_binary": base64.b64encode(b"new binary").decode(),
            "description_html": json.get("html", BODY),
            "description_json": {"type": "doc"},
            "update": "dXBkYXRl",
        }
        return response

    with mock.patch("plane.majelan.api.pages.requests.post", side_effect=answer) as post:
        yield post


@pytest.fixture
def admin_client(project):
    """Another admin of the project, who does not own the pages"""
    user = User.objects.create(email="admin2@plane.so", username="admin2")
    WorkspaceMember.objects.create(workspace=project.workspace, member=user, role=15)
    ProjectMember.objects.create(project=project, member=user, role=20, is_active=True)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=user, label="a", token="admin2-token").token)
    return client


@pytest.fixture
def outsider_client(project):
    """A member of the workspace who is not in the project"""
    user = User.objects.create(email="out@plane.so", username="out")
    WorkspaceMember.objects.create(workspace=project.workspace, member=user, role=15)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=user, label="o", token="out-token").token)
    return client


def ids(response):
    assert response.status_code == 200, response.data
    return {str(page["id"]) for page in response.data["results"]}


SCOPES = pytest.mark.parametrize("scope", ["project", "workspace"])


@pytest.mark.contract
@pytest.mark.django_db
class TestPageRights:
    @SCOPES
    def test_private_page_is_its_owner_s(self, api_key_client, admin_client, project, create_user, scope):
        page = make_page(project, create_user, access=Page.PRIVATE_ACCESS)

        assert ids(api_key_client.get(pages_url(project, scope=scope))) == {str(page.id)}
        assert ids(admin_client.get(pages_url(project, scope=scope))) == set()
        url = pages_url(project, page, scope)
        assert admin_client.get(url).status_code == 404
        assert admin_client.put(url, {"name": "x"}, format="json").status_code == 404
        assert admin_client.delete(url).status_code == 404
        assert admin_client.post(f"{url}archive/").status_code == 404
        assert admin_client.delete(f"{url}archive/").status_code == 404

    @SCOPES
    def test_guest_reads_what_the_project_lets_them(self, guest_client, project, create_user, live, scope):
        theirs = make_page(project, User.objects.get(username="guest"))
        page = make_page(project, create_user)
        url = pages_url(project, page, scope)

        assert ids(guest_client.get(pages_url(project, scope=scope))) == {str(theirs.id)}
        assert guest_client.get(url).status_code == 404

        project.guest_view_all_features = True
        project.save()
        assert ids(guest_client.get(pages_url(project, scope=scope))) == {str(theirs.id), str(page.id)}
        assert guest_client.get(url).status_code == 200
        assert guest_client.put(url, {"name": "x"}, format="json").status_code == 403
        assert guest_client.post(f"{url}archive/").status_code == 403
        live.assert_not_called()

    def test_guest_cannot_create(self, guest_client, project):
        response = guest_client.post(pages_url(project), {"name": "x", "description_html": BODY}, format="json")

        assert response.status_code == 403
        assert not Page.objects.exists()

    @SCOPES
    def test_member_updates_but_does_not_archive_or_delete(self, member_client, project, create_user, live, scope):
        page = make_page(project, create_user)
        url = pages_url(project, page, scope)

        assert member_client.put(url, {"name": "Renamed"}, format="json").status_code == 200
        assert member_client.post(f"{url}archive/").status_code == 403
        Page.objects.update(archived_at=timezone.now())
        assert member_client.delete(f"{url}archive/").status_code == 403
        assert member_client.delete(url).status_code == 403
        assert Page.objects.get().archived_at

    @SCOPES
    def test_admin_archives_and_deletes_a_public_page(self, admin_client, project, create_user, scope):
        page = make_page(project, create_user)
        url = pages_url(project, page, scope)

        assert admin_client.delete(url).status_code == 400
        assert admin_client.post(f"{url}archive/").status_code == 204
        assert Page.objects.get().archived_at
        assert admin_client.delete(f"{url}archive/").status_code == 204
        assert Page.objects.get().archived_at is None
        admin_client.post(f"{url}archive/")
        assert admin_client.delete(url).status_code == 204
        assert not Page.objects.exists()

    def test_outsiders(self, outsider_client, project, create_user, other_project, foreign_project):
        page = make_page(project, create_user)

        assert outsider_client.get(pages_url(project)).status_code == 403
        assert outsider_client.get(pages_url(project, page)).status_code == 403
        assert ids(outsider_client.get(pages_url(project, scope="workspace"))) == set()
        assert outsider_client.get(pages_url(project, page, "workspace")).status_code == 404
        assert outsider_client.get(pages_url(foreign_project, scope="workspace")).status_code == 403
        assert APIClient().get(pages_url(project)).status_code in (401, 403)

    def test_a_page_is_not_reached_through_another_project_or_workspace(
        self, api_key_client, project, create_user, other_project, foreign_project
    ):
        page = make_page(project, create_user)
        ProjectMember.objects.create(project=other_project, member=create_user, role=20)

        assert api_key_client.get(pages_url(other_project, page)).status_code == 404
        assert api_key_client.get(pages_url(foreign_project, page)).status_code == 404
        assert api_key_client.get(pages_url(foreign_project, page, "workspace")).status_code == 404

    def test_admin_role_in_another_project_does_not_count(self, member_client, project, other_project, create_user):
        page = make_page(project, create_user)
        member = User.objects.get(username="member")
        ProjectMember.objects.create(project=other_project, member=member, role=20)

        assert member_client.post(pages_url(project, page, "workspace", "archive/")).status_code == 403

    def test_archived_project_and_removed_link(self, api_key_client, project, create_user):
        page = make_page(project, create_user)
        ProjectPage.objects.get().delete()
        assert api_key_client.get(pages_url(project, page)).status_code == 404

        ProjectPage.objects.create(page=page, project=project, workspace=project.workspace)
        project.archived_at = timezone.now()
        project.save()
        assert ids(api_key_client.get(pages_url(project, scope="workspace"))) == set()
        assert api_key_client.get(pages_url(project)).status_code == 403


@pytest.mark.contract
@pytest.mark.django_db
class TestPages:
    def test_create_cleans_the_html(self, member_client, project):
        html = f'{BODY}<script>alert(1)</script><p><span data-comment-thread-id="t1">x</span></p>'
        response = member_client.post(
            pages_url(project),
            {"name": "N", "description_html": html, "access": 1, "external_id": "e", "external_source": "s"},
            format="json",
        )

        assert response.status_code == 201, response.data
        page = Page.objects.get()
        assert response.data["id"] == page.id
        assert response.data["projects"] == [str(project.id)]
        assert "description_binary" not in response.data
        assert "script" not in page.description_html and 'data-comment-thread-id="t1"' in page.description_html
        assert (page.owned_by.username, page.access, page.external_id) == ("member", 1, "e")
        assert page.description_binary is None

    @pytest.mark.parametrize(
        "body",
        [
            {},
            [],
            {"name": ""},
            {"name": "x", "description_html": ["a"]},
            {"name": "x", "parent_id": "5f2b7f3e-5e0c-4b0a-8f0e-3c6b0f0c9d11"},
            {"name": "x", "collection_id": "c"},
            {"name": "x", "archived_at": "2026-01-01"},
        ],
    )
    def test_create_refuses(self, api_key_client, project, body):
        assert api_key_client.post(pages_url(project), body, format="json").status_code == 400
        assert not Page.objects.exists()

    def test_workspace_create_needs_a_project(self, api_key_client, project):
        response = api_key_client.post(pages_url(project, scope="workspace"), {"name": "x"}, format="json")

        assert response.status_code == 400

    def test_list_is_paginated_without_bodies(self, api_key_client, project, create_user):
        pages = [make_page(project, create_user, name=str(i)) for i in range(3)]

        response = api_key_client.get(pages_url(project), {"per_page": 2})

        assert [p["name"] for p in response.data["results"]] == ["2", "1"]
        assert response.data["total_count"] == len(pages) and response.data["next_page_results"] is True
        assert not {"description_html", "description_binary"} & set(response.data["results"][0])

    def test_update(self, api_key_client, project, create_user, live, celery, django_capture_on_commit_callbacks):
        page = make_page(project, create_user, description_binary=b"old")

        with django_capture_on_commit_callbacks(execute=True):
            response = api_key_client.put(
                pages_url(project, page), {"name": "New name", "description_html": NEW_HTML}, format="json"
            )

        assert response.status_code == 200, response.data
        assert (response.data["name"], response.data["description_html"]) == ("New name", NEW_HTML)
        page.refresh_from_db()
        assert bytes(page.description_binary) == b"new binary"
        assert (page.name, page.description_html, page.description_stripped) == ("New name", NEW_HTML, "New")
        compute, publish = live.call_args_list
        assert compute.args == ("http://live:3000/live/page-content/",)
        assert compute.kwargs["headers"] == {"live-server-secret-key": "secret"}
        assert compute.kwargs["json"] == {
            "current": {"binary": base64.b64encode(b"old").decode(), "html": None, "name": "Page"},
            "html": NEW_HTML,
            "name": "New name",
        }
        assert publish.args == ("http://live:3000/live/page-content/publish/",)
        assert publish.kwargs["json"] == {"page_id": str(page.id), "update": "dXBkYXRl"}
        assert celery.call_count >= 2

    def test_update_of_a_page_never_opened(self, api_key_client, project, create_user, live):
        page = make_page(project, create_user)

        api_key_client.put(pages_url(project, page), {"name": "New name"}, format="json")

        assert live.call_args.kwargs["json"] == {
            "current": {"binary": None, "html": BODY, "name": "Page"},
            "name": "New name",
        }

    @pytest.mark.parametrize(
        "body", [{}, [], {"name": ""}, {"name": "x", "access": 1}, {"description_html": None}, {"is_locked": True}]
    )
    def test_update_refuses(self, api_key_client, project, create_user, live, body):
        page = make_page(project, create_user)

        assert api_key_client.put(pages_url(project, page), body, format="json").status_code == 400
        live.assert_not_called()

    @pytest.mark.parametrize("state", [{"is_locked": True}, {"archived_at": "2026-01-01"}])
    def test_update_refuses_a_locked_or_archived_page(self, api_key_client, project, create_user, live, state):
        page = make_page(project, create_user, **state)

        assert api_key_client.put(pages_url(project, page), {"name": "x"}, format="json").status_code == 400
        live.assert_not_called()

    @pytest.mark.parametrize("url", [None, "http://live:3000/live"])
    def test_live_down_changes_nothing(self, api_key_client, project, create_user, live, settings, url):
        settings.LIVE_URL = url
        live.side_effect = requests.ConnectionError()
        page = make_page(project, create_user)

        response = api_key_client.put(pages_url(project, page), {"description_html": NEW_HTML}, format="json")

        assert response.status_code == 502
        page.refresh_from_db()
        assert (page.description_html, page.description_binary) == (BODY, None)
