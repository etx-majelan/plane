# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest import mock

import pytest
from django.utils import timezone
from rest_framework import status

from plane.celery import app as celery_app
from plane.db.models import (
    FileAsset,
    Issue,
    IssueComment,
    IssueDescriptionVersion,
    IssueLink,
    IssueReaction,
    IssueRelation,
    IssueSubscriber,
    ProjectMember,
)
from plane.majelan.epic_type import ensure_epic_type


def make_issue(project, state, name="W", **kwargs):
    return Issue.objects.create(name=name, workspace=project.workspace, project=project, state=state, **kwargs)


@pytest.fixture
def epic(project, states, create_user):
    return make_issue(project, states["started"], name="E", type=ensure_epic_type(project), created_by=create_user)


@pytest.fixture
def plain(project, states, create_user):
    return make_issue(project, states["backlog"], name="P", created_by=create_user)


@pytest.fixture
def ids(workspace, project, states, epic, plain, create_user):
    """The ids every route of the table needs, with the sub-objects behind them"""
    common = {"workspace": workspace, "project": project}
    archived = make_issue(project, states["completed"], name="A", type=epic.type, archived_at=timezone.now().date())
    attachment = FileAsset.objects.create(
        attributes={"name": "a.txt", "type": "text/plain", "size": 1},
        asset=f"{workspace.id}/a.txt",
        workspace=workspace,
        project=project,
        issue_id=epic.id,
        entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
        is_uploaded=True,
        created_by=create_user,
    )
    # Relation and subscription for the remove-relation and unsubscribe rows.
    IssueRelation.objects.create(issue=epic, related_issue=plain, relation_type="relates_to", **common)
    IssueSubscriber.objects.create(issue=epic, subscriber=create_user, **common)
    return {
        "slug": workspace.slug,
        "pid": project.id,
        "epic": epic.id,
        "plain": plain.id,
        "archived": archived.id,
        "comment": IssueComment.objects.create(issue=epic, actor=create_user, comment_html="<p>c</p>", **common).id,
        "link": IssueLink.objects.create(issue=epic, url="https://example.com", **common).id,
        "reaction": IssueReaction.objects.create(issue=epic, actor=create_user, reaction="1f600", **common).reaction,
        "attachment": attachment.id,
        "version": IssueDescriptionVersion.objects.create(issue=epic, owned_by=create_user, **common).id,
    }


P = "/api/workspaces/{slug}/projects/{pid}/"
ASSETS = "/api/assets/v2/workspaces/{slug}/projects/{pid}/epics/{epic}/attachments/"

# (method, url, body): every epic route the web calls, formatted with ids
ROUTES = [
    ("get", P + "epics/", None),
    ("post", P + "epics/", {"name": "New"}),
    ("get", P + "epics-detail/", None),
    ("get", P + "v2/epics/", None),
    ("get", P + "epics/list/?issues={epic}", None),
    ("get", P + "epics/{epic}/", None),
    ("patch", P + "epics/{epic}/", {"name": "Renamed"}),
    ("delete", P + "epics/{epic}/", None),
    ("get", P + "epics/{epic}/history/", None),
    ("get", P + "epics/{epic}/comments/", None),
    ("post", P + "epics/{epic}/comments/", {"comment_html": "<p>x</p>"}),
    ("get", P + "epics/{epic}/comments/{comment}/", None),
    ("patch", P + "epics/{epic}/comments/{comment}/", {"comment_html": "<p>y</p>"}),
    ("delete", P + "epics/{epic}/comments/{comment}/", None),
    ("get", P + "epics/{epic}/reactions/", None),
    ("post", P + "epics/{epic}/reactions/", {"reaction": "1f44d"}),
    ("delete", P + "epics/{epic}/reactions/{reaction}/", None),
    ("get", P + "epics/{epic}/issue-relation/", None),
    ("post", P + "epics/{epic}/issue-relation/", {"relation_type": "relates_to", "issues": ["{plain}"]}),
    ("post", P + "epics/{epic}/remove-relation/", {"relation_type": "relates_to", "related_issue": "{plain}"}),
    ("get", P + "epics/{epic}/issues/", None),
    ("post", P + "epics/{epic}/issues/", {"sub_issue_ids": ["{plain}"]}),
    ("get", P + "epics/{epic}/links/", None),
    ("post", P + "epics/{epic}/links/", {"url": "https://example.org"}),
    ("get", P + "epics/{epic}/links/{link}/", None),
    ("patch", P + "epics/{epic}/links/{link}/", {"title": "T"}),
    ("delete", P + "epics/{epic}/links/{link}/", None),
    ("get", P + "epics/{epic}/subscribe/", None),
    ("post", P + "epics/{epic}/subscribe/", None),
    ("delete", P + "epics/{epic}/subscribe/", None),
    ("get", P + "epics/{archived}/archive/", None),
    ("post", P + "epics/{epic}/archive/", None),
    ("delete", P + "epics/{archived}/archive/", None),
    ("get", P + "epics/{epic}/description-versions/", None),
    ("get", P + "epics/{epic}/description-versions/{version}/", None),
    ("get", ASSETS, None),
    ("post", ASSETS, {"name": "b.txt", "type": "text/plain", "size": 1}),
    ("get", ASSETS + "{attachment}/", None),
    ("patch", ASSETS + "{attachment}/", None),
    ("delete", ASSETS + "{attachment}/", None),
]


def fill(value, ids):
    if isinstance(value, str):
        return value.format(**ids)
    if isinstance(value, list):
        return [fill(v, ids) for v in value]
    if isinstance(value, dict):
        return {k: fill(v, ids) for k, v in value.items()}
    return value


def call(client, method, url, body=None):
    return getattr(client, method)(url, body, format="json")


@pytest.fixture
def celery_eager():
    """Run the activity tasks in-process, so the history rows exist"""
    always_eager, propagates = celery_app.conf.task_always_eager, celery_app.conf.task_eager_propagates
    celery_app.conf.task_always_eager, celery_app.conf.task_eager_propagates = True, False
    yield
    celery_app.conf.task_always_eager, celery_app.conf.task_eager_propagates = always_eager, propagates


@pytest.mark.contract
@pytest.mark.django_db
class TestEpicRoutes:
    @pytest.mark.parametrize("method,url,body", ROUTES)
    def test_served(self, session_client, mock_celery, ids, method, url, body):
        with mock.patch("plane.app.views.issue.attachment.S3Storage") as storage:
            storage.return_value.generate_presigned_url.return_value = "https://example.com/s"
            storage.return_value.generate_presigned_post.return_value = {}
            response = call(session_client, method, fill(url, ids), fill(body, ids))

        assert response.status_code not in (404, 405), response.content
        assert response.status_code < 500, response.content

    @pytest.mark.parametrize("method,body", [("get", None), ("patch", {"name": "X"}), ("delete", None)])
    def test_plain_item_is_404_on_epic_detail(self, session_client, mock_celery, ids, plain, method, body):
        response = call(session_client, method, fill(P + "epics/{plain}/", ids), body)

        assert response.status_code == status.HTTP_404_NOT_FOUND
        plain.refresh_from_db()
        assert plain.name == "P"
        assert Issue.objects.filter(pk=plain.pk).exists()

    @pytest.mark.parametrize(
        "url", [P + "epics/", P + "epics-detail/", P + "v2/epics/", P + "epics/list/?issues={epic},{plain}"]
    )
    def test_lists_hold_epics_only(self, session_client, ids, url):
        data = session_client.get(fill(url, ids)).json()
        rows = data if isinstance(data, list) else data["results"]

        assert [str(r["id"]) for r in rows] == [str(ids["epic"])]

    def test_put_is_not_served(self, session_client, ids):
        response = call(session_client, "put", fill(P + "epics/{epic}/", ids), {"name": "X", "type": None})

        assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED

    def test_create_sets_the_epic_type(self, session_client, mock_celery, ids, project):
        response = call(session_client, "post", fill(P + "epics/", ids), {"name": "New"})

        assert response.status_code == status.HTTP_201_CREATED, response.content
        assert Issue.objects.get(pk=response.json()["id"]).type == ensure_epic_type(project)

    def test_create_is_400_when_epics_are_off(self, session_client, workspace, other_project, create_user):
        ProjectMember.objects.create(project=other_project, member=create_user, role=20, is_active=True)
        url = P.format(slug=workspace.slug, pid=other_project.id) + "epics/"

        response = call(session_client, "post", url, {"name": "New"})

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "upgrade" not in response.content.decode().lower()
        assert not Issue.objects.filter(project=other_project).exists()

    def test_patch_keeps_the_epic_type(self, session_client, mock_celery, ids, epic):
        call(session_client, "patch", fill(P + "epics/{epic}/", ids), {"type": None, "type_id": None})

        epic.refresh_from_db()
        assert epic.type is not None and epic.type.is_epic

    def test_epic_cannot_be_a_child_of_an_epic(self, session_client, mock_celery, ids, project, states):
        other = make_issue(project, states["backlog"], name="E2", type=ensure_epic_type(project))

        response = call(
            session_client, "post", fill(P + "epics/{epic}/issues/", ids), {"sub_issue_ids": [str(other.id)]}
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        other.refresh_from_db()
        assert other.parent_id is None

    @pytest.mark.parametrize("key", ["parent_id", "parent"])
    def test_epic_cannot_get_an_epic_parent(self, session_client, mock_celery, ids, project, states, key):
        other = make_issue(project, states["backlog"], name="E2", type=ensure_epic_type(project))

        created = call(session_client, "post", fill(P + "epics/", ids), {"name": "New", key: str(other.id)})
        patched = call(session_client, "patch", fill(P + "epics/{epic}/", ids), {key: str(other.id)})

        assert (created.status_code, patched.status_code) == (400, 400)
        assert not Issue.objects.filter(parent=other).exists()

    def test_delete_keeps_children_unparented(self, session_client, mock_celery, ids, project, states, epic):
        child = make_issue(project, states["backlog"], name="C", parent=epic)

        response = call(session_client, "delete", fill(P + "epics/{epic}/", ids))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        child = Issue.objects.get(pk=child.pk)
        assert child.parent_id is None

    def test_history_maps_epic_activity_types(self, session_client, celery_eager, ids):
        call(session_client, "patch", fill(P + "epics/{epic}/", ids), {"name": "Renamed"})
        history = fill(P + "epics/{epic}/history/", ids)

        properties = session_client.get(history, {"activity_type": "epic-property"}).json()
        comments = session_client.get(history, {"activity_type": "epic-comment"}).json()

        assert any(row.get("field") == "name" and row.get("new_value") == "Renamed" for row in properties)
        assert all("comment_html" not in row for row in properties)
        assert [row["id"] for row in comments] == [str(ids["comment"])]
