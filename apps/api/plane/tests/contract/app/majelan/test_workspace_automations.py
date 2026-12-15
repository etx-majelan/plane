# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Project, User, WorkspaceMember
from plane.majelan.github import automation as github
from plane.majelan.models import ProjectStateLink, WorkspaceState
from plane.majelan.pages import automation as pages
from plane.majelan.pages.models import PageStatusSettings
from plane.tests.contract.api.majelan.conftest import celery_eager, other_project, project, states  # noqa: F401

pytestmark = [pytest.mark.contract, pytest.mark.django_db]


def url(project):
    return f"/api/workspaces/{project.workspace.slug}/majelan/automations/"


def copy(template, project):
    return str(ProjectStateLink.objects.get(template=template, project=project).state_id)


@pytest.fixture
def templates(session_client, project, states, other_project):
    """Workspace states In Progress, Done and Cancelled, copied into both projects"""
    created = {}
    for name, group, sequence in (
        ("In Progress", "started", 35000),
        ("Done", "completed", 45000),
        ("Cancelled", "cancelled", 55000),
    ):
        response = session_client.post(
            f"/api/workspaces/{project.workspace.slug}/majelan/states/",
            {"name": name, "color": "#111111", "group": group, "sequence": sequence},
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED, response.content
        created[group] = WorkspaceState.objects.get(pk=response.json()["id"])
    return created


def test_patch_needs_workspace_states(session_client, project, states):
    response = session_client.patch(url(project), {"automations": {"archive_in": 1}}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert session_client.get(url(project)).json()["available"] is False


def test_projects_keep_their_mapping_until_the_workspace_sets_one(session_client, project, templates, other_project):
    PageStatusSettings.objects.create(project=project, state_mapping={"approved": copy(templates["started"], project)})
    assert pages.effective_mapping(project)["approved"] == copy(templates["started"], project)
    assert session_client.get(url(project)).json()["github_state_mapping"] is None


def test_workspace_mapping_reaches_every_project(session_client, project, templates, other_project):
    mapping = {"opened": str(templates["started"].id), "production": str(templates["completed"].id)}
    response = session_client.patch(url(project), {"github_state_mapping": mapping}, format="json")
    assert response.status_code == status.HTTP_200_OK, response.content
    for target in (project, other_project):
        effective = github.effective_mapping(target)
        assert effective["opened"] == copy(templates["started"], target)
        assert effective["production"] == copy(templates["completed"], target)
        assert effective["merged"] is None
    # A project created afterwards resolves it through its own copies too
    response = session_client.post(
        f"/api/workspaces/{project.workspace.slug}/projects/", {"name": "New", "identifier": "NEW"}, format="json"
    )
    new = Project.objects.get(identifier="NEW")
    assert github.effective_mapping(new)["production"] == copy(templates["completed"], new)


def test_project_mapping_writes_refused_once_imposed(session_client, project, templates):
    mapping_url = f"/api/workspaces/{project.workspace.slug}/projects/{project.id}/page-status/"
    pages_mapping = {"approved": str(templates["completed"].id)}
    assert session_client.patch(url(project), {"page_status_mapping": pages_mapping}, format="json").status_code == 200
    response = session_client.get(mapping_url)
    assert response.json()["imposed"] is True
    assert response.json()["state_mapping"]["approved"] == copy(templates["completed"], project)
    response = session_client.patch(mapping_url, {"state_mapping": {"approved": None}}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "Workspace settings" in response.json()["error"]


def test_mapping_takes_workspace_states_only(session_client, project, states, templates):
    response = session_client.patch(
        url(project), {"github_state_mapping": {"opened": str(states["started"].id)}}, format="json"
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    response = session_client.patch(url(project), {"github_state_mapping": {"unknown": None}}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_automations_written_onto_every_project(session_client, project, templates, other_project, celery_eager):
    values = {"archive_in": 3, "close_in": 2, "close_state": str(templates["cancelled"].id)}
    response = session_client.patch(url(project), {"automations": values}, format="json")
    assert response.status_code == status.HTTP_200_OK, response.content
    for target in (project, other_project):
        target.refresh_from_db()
        assert (target.archive_in, target.close_in) == (3, 2)
        assert str(target.default_state_id) == copy(templates["cancelled"], target)
    session_client.post(
        f"/api/workspaces/{project.workspace.slug}/projects/", {"name": "New", "identifier": "NEW"}, format="json"
    )
    new = Project.objects.get(identifier="NEW")
    assert (new.archive_in, new.close_in, str(new.default_state_id)) == (3, 2, copy(templates["cancelled"], new))


@pytest.mark.parametrize("prefix,client_name", [("/api/", "session_client"), ("/api/v1/", "api_key_client")])
def test_project_automation_writes_refused_once_imposed(
    request, session_client, project, templates, prefix, client_name
):
    values = {"archive_in": 1, "close_in": 0, "close_state": None}
    assert session_client.patch(url(project), {"automations": values}, format="json").status_code == 200
    client = request.getfixturevalue(client_name)
    project_url = f"{prefix}workspaces/{project.workspace.slug}/projects/{project.id}/"
    response = client.patch(project_url, {"close_in": 4}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    # Unchanged values and other fields still go through
    assert client.patch(project_url, {"archive_in": 1, "name": "Renamed"}, format="json").status_code == 200


def test_automation_values_validated(session_client, project, templates):
    for values in (
        {"archive_in": 13, "close_in": 0, "close_state": None},
        {"archive_in": 1, "close_in": "2", "close_state": None},
        {"archive_in": 1, "close_in": 1, "close_state": str(templates["completed"].id)},
    ):
        response = session_client.patch(url(project), {"automations": values}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST, values


def test_template_used_by_automations_cannot_be_deleted(session_client, project, templates):
    mapping = {"production": str(templates["completed"].id)}
    session_client.patch(url(project), {"github_state_mapping": mapping}, format="json")
    response = session_client.delete(
        f"/api/workspaces/{project.workspace.slug}/majelan/states/{templates['completed'].id}/"
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "automations" in response.json()["error"]


def test_member_cannot_patch(project, templates):
    member = User.objects.create(email="member@plane.so", username="member")
    WorkspaceMember.objects.create(workspace=project.workspace, member=member, role=15)
    client = APIClient()
    client.force_authenticate(user=member)
    assert client.get(url(project)).status_code == status.HTTP_200_OK
    assert client.patch(url(project), {"automations": {}}, format="json").status_code == status.HTTP_403_FORBIDDEN
