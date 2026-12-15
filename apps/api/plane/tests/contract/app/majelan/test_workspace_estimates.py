# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Estimate, EstimatePoint, Issue, IssueLabel, Label, Project, User, WorkspaceMember
from plane.tests.contract.api.majelan.conftest import other_project, project, states  # noqa: F401

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

HOURS_ROWS = ((1, "60"), (2, "120"), (3, "180"))
HOURS = {"type": "time", "points": [{"value": str(minutes)} for minutes in (60, 120, 180)]}


def url(project):
    return f"/api/workspaces/{project.workspace.slug}/majelan/estimate/"


def points(project):
    project.refresh_from_db()
    return dict(EstimatePoint.objects.filter(estimate_id=project.estimate_id).values_list("key", "value"))


def impose(client, project, value):
    return client.patch(url(project), {"estimate": value}, format="json")


def test_workspace_estimate_reaches_every_project_and_new_ones(session_client, project, other_project):
    assert session_client.get(url(project)).json()["estimate"] is None
    response = impose(session_client, project, HOURS)
    assert response.status_code == status.HTTP_200_OK, response.content
    assert response.json()["estimate"]["points"][0] == {"key": 1, "value": "60"}
    for target in (project, other_project):
        assert points(target) == {1: "60", 2: "120", 3: "180"}
        assert target.estimate.type == "time"
    # No workspace states needed: a project created afterwards takes the estimate too
    session_client.post(
        f"/api/workspaces/{project.workspace.slug}/projects/", {"name": "New", "identifier": "NEW"}, format="json"
    )
    assert points(Project.objects.get(identifier="NEW")) == {1: "60", 2: "120", 3: "180"}


def test_existing_estimate_and_item_values_kept(session_client, project, states):
    estimate = Estimate.objects.create(project=project, name="Time", type="time")
    rows = {k: EstimatePoint.objects.create(estimate=estimate, project=project, key=k, value=v) for k, v in HOURS_ROWS}
    Project.objects.filter(pk=project.pk).update(estimate=estimate)
    issue = Issue.objects.create(project=project, name="Sized", state=states["backlog"], estimate_point=rows[2])
    edited = {"type": "time", "points": [{"value": "60"}, {"value": "90"}, {"value": "180"}, {"value": "240"}]}
    assert impose(session_client, project, edited).status_code == status.HTTP_200_OK
    project.refresh_from_db()
    assert project.estimate_id == estimate.id
    issue.refresh_from_db()
    assert issue.estimate_point_id == rows[2].id and issue.estimate_point.value == "90"
    assert points(project) == {1: "60", 2: "90", 3: "180", 4: "240"}


def test_changes_dropping_item_values_refused(session_client, project, states):
    assert impose(session_client, project, HOURS).status_code == status.HTTP_200_OK
    point = EstimatePoint.objects.get(estimate_id=Project.objects.get(pk=project.pk).estimate_id, key=3)
    Issue.objects.create(project=project, name="Sized", state=states["backlog"], estimate_point=point)
    shorter = {"type": "time", "points": HOURS["points"][:2]}
    assert impose(session_client, project, shorter).status_code == status.HTTP_400_BAD_REQUEST
    categories = {"type": "categories", "points": [{"value": "S"}, {"value": "M"}, {"value": "L"}]}
    assert impose(session_client, project, categories).status_code == status.HTTP_400_BAD_REQUEST
    assert points(project) == {1: "60", 2: "120", 3: "180"}


@pytest.mark.parametrize(
    "value",
    [
        {"type": "time", "points": [{"value": "60"}]},
        {"type": "time", "points": [{"value": "1h"}, {"value": "2h"}]},
        {"type": "points", "points": [{"value": "1"}, {"value": "1"}]},
        {"type": "hours", "points": [{"value": "1"}, {"value": "2"}]},
        None,
    ],
)
def test_values_validated(session_client, project, value):
    assert impose(session_client, project, value).status_code == status.HTTP_400_BAD_REQUEST


def test_project_estimate_writes_refused_once_imposed(session_client, api_key_client, project):
    slug = project.workspace.slug
    body = {"estimate": {"name": "Mine", "type": "points"}, "estimate_points": [{"key": 1, "value": "1"}]}
    create = f"/api/workspaces/{slug}/projects/{project.id}/estimates/"
    # Upstream behaviour until the workspace sets an estimate
    assert session_client.post(create, body, format="json").status_code == status.HTTP_200_OK
    assert impose(session_client, project, HOURS).status_code == status.HTTP_200_OK
    response = session_client.post(create, body, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "Workspace settings" in response.json()["error"]
    project.refresh_from_db()
    for prefix, client in (("/api/", session_client), ("/api/v1/", api_key_client)):
        project_url = f"{prefix}workspaces/{slug}/projects/{project.id}/"
        assert client.patch(project_url, {"estimate": None}, format="json").status_code == 400
        unchanged = {"estimate": str(project.estimate_id), "name": "Renamed"}
        assert client.patch(project_url, unchanged, format="json").status_code == 200


def test_items_still_take_an_estimate(session_client, project, states):
    assert impose(session_client, project, HOURS).status_code == status.HTTP_200_OK
    issue = Issue.objects.create(project=project, name="To size", state=states["backlog"])
    label = Label.objects.create(project=project, workspace=project.workspace, name="bug")
    IssueLabel.objects.create(issue=issue, label=label, project=project, workspace=project.workspace)
    point = EstimatePoint.objects.get(estimate_id=Project.objects.get(pk=project.pk).estimate_id, key=2)
    response = session_client.patch(
        f"/api/workspaces/{project.workspace.slug}/projects/{project.id}/issues/{issue.id}/",
        {"estimate_point": str(point.id)},
        format="json",
    )
    assert response.status_code in (status.HTTP_200_OK, status.HTTP_204_NO_CONTENT), response.content
    issue.refresh_from_db()
    assert issue.estimate_point_id == point.id


def test_member_cannot_patch(project):
    member = User.objects.create(email="member@plane.so", username="member")
    WorkspaceMember.objects.create(workspace=project.workspace, member=member, role=15)
    client = APIClient()
    client.force_authenticate(user=member)
    assert client.get(url(project)).status_code == status.HTTP_200_OK
    assert impose(client, project, HOURS).status_code == status.HTTP_403_FORBIDDEN
