# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Issue, IssueLabel, Label, Project, StateGroup, User, WorkspaceMember
from plane.majelan.labels import LABEL_REQUIRED
from plane.majelan.slack.workitems import create_work_item
from plane.tests.contract.api.majelan.conftest import celery_eager, project, states  # noqa: F401

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

APP = "/api/workspaces/{slug}/projects/{pid}/"
V1 = "/api/v1/workspaces/{slug}/projects/{pid}/"
WS = "/api/workspaces/{slug}/majelan/labels/"


def url(template, project, path=""):
    return template.format(slug=project.workspace.slug, pid=project.id) + path


@pytest.fixture
def ws_label(project):
    return Label.objects.create(workspace=project.workspace, name="Bug")


def test_app_create_needs_a_label(session_client, project, ws_label, celery_eager):
    response = session_client.post(url(APP, project, "issues/"), {"name": "A"}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json() == {"label_ids": [LABEL_REQUIRED]}

    response = session_client.post(
        url(APP, project, "issues/"), {"name": "A", "label_ids": [str(ws_label.id)]}, format="json"
    )
    assert response.status_code == status.HTTP_201_CREATED, response.content
    assert list(IssueLabel.objects.filter(issue_id=response.json()["id"]).values_list("label_id", flat=True)) == [
        ws_label.id
    ]


def test_app_update_checks_the_resulting_labels(session_client, project, states, ws_label, celery_eager):
    issue = Issue.objects.create(name="Old", project=project, workspace=project.workspace, state=states["backlog"])
    detail = url(APP, project, f"issues/{issue.id}/")

    assert session_client.patch(detail, {"priority": "high"}, format="json").status_code == 400
    assert session_client.patch(detail, {"label_ids": [str(ws_label.id)]}, format="json").status_code == 204
    # Labels kept: any other change goes through; removing them all does not
    assert session_client.patch(detail, {"priority": "high"}, format="json").status_code == 204
    response = session_client.patch(detail, {"label_ids": []}, format="json")
    assert response.status_code == 400 and response.json() == {"label_ids": [LABEL_REQUIRED]}


def test_intake_requests_are_exempt(project, states, create_user, celery_eager):
    issue = create_work_item(project, create_user, "Request", "<p></p>", as_intake=True)
    assert issue.state.group == StateGroup.TRIAGE.value
    assert not IssueLabel.objects.filter(issue=issue).exists()


def test_v1_create_needs_a_label(api_key_client, project, states, ws_label, celery_eager):
    response = api_key_client.post(url(V1, project, "work-items/"), {"name": "A"}, format="json")
    assert response.status_code == 400 and response.json()["labels"] == [LABEL_REQUIRED]

    response = api_key_client.post(
        url(V1, project, "work-items/"), {"name": "A", "labels": [str(ws_label.id)]}, format="json"
    )
    assert response.status_code == 201, response.content


def test_project_lists_show_workspace_labels(session_client, api_key_client, project, ws_label):
    own = Label.objects.create(project=project, workspace=project.workspace, name="Own")
    app = {row["id"] for row in session_client.get(url(APP, project, "issue-labels/")).json()}
    v1 = {row["id"] for row in api_key_client.get(url(V1, project, "labels/")).json()["results"]}
    ws = {row["id"] for row in session_client.get(f"/api/workspaces/{project.workspace.slug}/labels/").json()}
    assert app == v1 == ws == {str(own.id), str(ws_label.id)}


def test_labels_come_once_when_the_workspace_has_several_projects(
    session_client, api_key_client, project, states, ws_label, celery_eager
):
    Project.objects.create(name="Other", identifier="OTHER", workspace=project.workspace)
    own = Label.objects.create(project=project, workspace=project.workspace, name="Own")
    both = sorted([str(own.id), str(ws_label.id)])
    app = session_client.get(url(APP, project, "issue-labels/")).json()
    v1 = api_key_client.get(url(V1, project, "labels/")).json()["results"]
    assert sorted(row["id"] for row in app) == sorted(row["id"] for row in v1) == both

    issue = Issue.objects.create(name="A", project=project, workspace=project.workspace, state=states["backlog"])
    detail = url(APP, project, f"issues/{issue.id}/")
    assert session_client.patch(detail, {"label_ids": both}, format="json").status_code == 204
    assert IssueLabel.objects.filter(issue=issue).count() == 2


def test_workspace_label_crud(session_client, project):
    created = session_client.post(url(WS, project), {"name": "Infra", "color": "#ff0000"}, format="json")
    assert created.status_code == 201, created.content
    label = Label.objects.get(pk=created.json()["id"])
    assert label.project_id is None and label.workspace_id == project.workspace_id

    assert session_client.post(url(WS, project), {"name": "Infra"}, format="json").status_code == 400
    detail = url(WS, project, f"{label.id}/")
    assert session_client.patch(detail, {"name": "Infra2"}, format="json").json()["name"] == "Infra2"
    # Project routes cannot change a workspace label
    project_detail = url(APP, project, f"issue-labels/{label.id}/")
    assert session_client.patch(project_detail, {"name": "X"}, format="json").status_code == 404
    assert session_client.delete(detail).status_code == 204
    assert not Label.objects.filter(pk=label.id).exists()


def test_workspace_labels_need_a_workspace_admin(project):
    member = User.objects.create(email="member@plane.so", username="member")
    WorkspaceMember.objects.create(workspace=project.workspace, member=member, role=15)
    client = APIClient()
    client.force_authenticate(user=member)
    assert client.post(url(WS, project), {"name": "Infra"}, format="json").status_code == 403


def test_slack_items_get_the_slack_label(project, states, create_user, celery_eager):
    issue = create_work_item(project, create_user, "From Slack", "<p></p>")
    assert [lb.name for lb in Label.objects.filter(label_issue__issue=issue)] == ["Slack"]
    # A project label named Slack wins over the workspace one
    own = Label.objects.create(project=project, workspace=project.workspace, name="slack")
    issue = create_work_item(project, create_user, "Again", "<p></p>")
    assert list(IssueLabel.objects.filter(issue=issue).values_list("label_id", flat=True)) == [own.id]
