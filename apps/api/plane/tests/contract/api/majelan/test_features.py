# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status

from plane.db.models import Issue, IssueType, Project
from plane.majelan.epic_type import ensure_epic_type, get_epic_type


def workspace_url(workspace):
    return f"/api/v1/workspaces/{workspace.slug}/features/"


def project_url(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/features/"


@pytest.mark.contract
@pytest.mark.django_db
class TestWorkspaceFeatures:
    def test_workspace_features(self, api_key_client, workspace):
        response = api_key_client.get(workspace_url(workspace))

        assert response.status_code == status.HTTP_200_OK
        assert response.data["initiatives"] is True
        assert response.data["work_item_types"] is False
        assert response.data["states_owned_by_workspace"] is False

    def test_workspace_features_cannot_disable_initiatives(self, api_key_client, workspace):
        response = api_key_client.patch(workspace_url(workspace), {"initiatives": False}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "upgrade your plan" not in response.content.decode().lower()

    @pytest.mark.parametrize("body", [{"initiatives": 1}, {"foo": None}, {"teams": 0}])
    def test_workspace_features_rejects_non_matching_values(self, api_key_client, workspace, body):
        response = api_key_client.patch(workspace_url(workspace), body, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_workspace_features_matching_value(self, api_key_client, workspace):
        response = api_key_client.patch(workspace_url(workspace), {"initiatives": True}, format="json")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["initiatives"] is True

    def test_workspace_features_patch_refused_to_non_admins(self, member_client, workspace):
        response = member_client.patch(workspace_url(workspace), {"initiatives": True}, format="json")

        assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.contract
@pytest.mark.django_db
class TestProjectFeatures:
    def test_project_features_get(self, api_key_client, workspace, project):
        response = api_key_client.get(project_url(workspace, project))

        assert response.status_code == status.HTTP_200_OK
        assert response.data["epics"] is False
        assert response.data["work_item_types"] == project.is_issue_type_enabled
        assert response.data["modules"] == project.module_view
        assert response.data["cycles"] == project.cycle_view
        assert response.data["views"] == project.issue_views_view
        assert response.data["pages"] == project.page_view
        assert response.data["intakes"] == project.intake_view

    def test_project_enable_epics(self, api_key_client, workspace, project):
        response = api_key_client.patch(project_url(workspace, project), {"epics": True}, format="json")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["epics"] is True
        assert get_epic_type(project) is not None
        project.refresh_from_db()
        assert project.is_issue_type_enabled

    def test_project_disable_epics_refused_while_epics_exist(self, api_key_client, workspace, project, states):
        api_key_client.patch(project_url(workspace, project), {"epics": True}, format="json")
        epic_type = get_epic_type(project)
        epic = Issue.objects.create(
            name="Epic 1", workspace=workspace, project=project, state=states["backlog"], type=epic_type
        )

        response = api_key_client.patch(project_url(workspace, project), {"epics": False}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert get_epic_type(project) == epic_type
        epic = Issue.objects.get(id=epic.id)
        assert epic.type_id == epic_type.id
        assert epic.deleted_at is None

    def test_project_disable_epics_when_none_left(self, api_key_client, workspace, project):
        api_key_client.patch(project_url(workspace, project), {"epics": True}, format="json")

        response = api_key_client.patch(project_url(workspace, project), {"epics": False}, format="json")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["epics"] is False
        assert not IssueType.objects.filter(workspace=workspace, is_epic=True).exists()

    def test_project_features_patch_toggles_flags(self, api_key_client, workspace, project):
        response = api_key_client.patch(
            project_url(workspace, project), {"modules": True, "work_item_types": True}, format="json"
        )

        assert response.status_code == status.HTTP_200_OK
        project = Project.objects.get(id=project.id)
        assert project.module_view is True
        assert project.is_issue_type_enabled is True

    def test_project_features_non_member_refused(self, api_key_client, workspace, other_project):
        response = api_key_client.get(project_url(workspace, other_project))

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_project_features_patch_refused_to_members(self, member_client, workspace, project):
        client = member_client

        assert client.get(project_url(workspace, project)).status_code == status.HTTP_200_OK
        response = client.patch(project_url(workspace, project), {"modules": True}, format="json")

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Project.objects.get(id=project.id).module_view is False

    def test_project_types_off_refused_while_epics_on(self, api_key_client, workspace, project):
        api_key_client.patch(project_url(workspace, project), {"epics": True}, format="json")

        response = api_key_client.patch(
            project_url(workspace, project), {"work_item_types": False, "modules": True}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "upgrade your plan" not in response.content.decode().lower()
        project = Project.objects.get(id=project.id)
        assert project.is_issue_type_enabled is True
        assert project.module_view is False
        assert get_epic_type(project) is not None

    @pytest.mark.parametrize("body", [{"epics": "false"}, {"modules": 1}, {"work_item_types": None}])
    def test_project_features_rejects_non_boolean_values(self, api_key_client, workspace, project, body):
        api_key_client.patch(project_url(workspace, project), {"epics": True}, format="json")

        response = api_key_client.patch(project_url(workspace, project), body, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert next(iter(body)) in response.data["error"]
        project = Project.objects.get(id=project.id)
        assert get_epic_type(project) is not None
        assert project.is_issue_type_enabled is True
        assert project.module_view is False

    def test_project_enable_epics_with_types_off_refused(self, api_key_client, workspace, project):
        response = api_key_client.patch(
            project_url(workspace, project), {"epics": True, "work_item_types": False}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        project = Project.objects.get(id=project.id)
        assert get_epic_type(project) is None
        assert project.is_issue_type_enabled is False
