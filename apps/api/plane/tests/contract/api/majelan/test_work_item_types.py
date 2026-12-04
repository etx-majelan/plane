# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status

from plane.db.models import Issue, IssueType
from plane.db.models.issue_type import ProjectIssueType
from plane.majelan.epic_type import ensure_epic_type, get_epic_type


def types_url(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-item-types/"


def type_url(workspace, project, issue_type):
    return f"{types_url(workspace, project)}{issue_type.id}/"


def linked_type(project, name):
    issue_type = IssueType.objects.create(workspace=project.workspace, name=name)
    ProjectIssueType.objects.create(project=project, workspace=project.workspace, issue_type=issue_type)
    return issue_type


@pytest.mark.contract
@pytest.mark.django_db
class TestWorkItemTypes:
    def test_list_is_bare_array_of_linked_types(self, api_key_client, workspace, project):
        linked_type(project, "Bug")
        linked_type(project, "Task")
        IssueType.objects.create(workspace=workspace, name="Unlinked")

        response = api_key_client.get(types_url(workspace, project))

        assert response.status_code == status.HTTP_200_OK
        assert isinstance(response.json(), list)
        assert sorted(t["name"] for t in response.json()) == ["Bug", "Task"]

    def test_create_type_links_it_to_project(self, api_key_client, workspace, project):
        response = api_key_client.post(types_url(workspace, project), {"name": "Bug", "is_epic": True}, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["is_epic"] is False
        assert response.data["project_ids"] == [str(project.id)]
        assert get_epic_type(project) is None

    def test_create_named_epic_turns_epics_on(self, api_key_client, workspace, project):
        first = api_key_client.post(types_url(workspace, project), {"name": "Epic"}, format="json")
        second = api_key_client.post(types_url(workspace, project), {"name": " Epic "}, format="json")

        assert first.status_code == status.HTTP_201_CREATED
        assert first.data["is_epic"] is True
        assert second.status_code == status.HTTP_201_CREATED
        assert second.data["id"] == first.data["id"]
        assert IssueType.objects.filter(name="Epic", project_issue_types__project=project).count() == 1
        project.refresh_from_db()
        assert project.is_issue_type_enabled is True

    def test_get_one_type(self, api_key_client, workspace, project):
        bug = linked_type(project, "Bug")

        response = api_key_client.get(type_url(workspace, project, bug))

        assert response.status_code == status.HTTP_200_OK
        assert response.data["name"] == "Bug"

    def test_type_of_another_project_not_found(self, api_key_client, workspace, project, other_project):
        foreign = linked_type(other_project, "Bug")

        response = api_key_client.get(type_url(workspace, project, foreign))

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_cannot_unflag_or_rename_epic_type(self, api_key_client, workspace, project):
        epic_type = ensure_epic_type(project)
        url = type_url(workspace, project, epic_type)

        assert api_key_client.patch(url, {"is_epic": False}, format="json").status_code == 400
        assert api_key_client.patch(url, {"name": "Feature"}, format="json").status_code == 400
        response = api_key_client.patch(url, {"description": "x"}, format="json")

        assert response.status_code == status.HTTP_200_OK
        epic_type.refresh_from_db()
        assert (epic_type.name, epic_type.is_epic, epic_type.description) == ("Epic", True, "x")

    def test_patch_type_ignores_is_epic(self, api_key_client, workspace, project):
        bug = linked_type(project, "Bug")

        response = api_key_client.patch(
            type_url(workspace, project, bug), {"name": "Defect", "is_epic": True}, format="json"
        )

        assert response.status_code == status.HTTP_200_OK
        assert (response.data["name"], response.data["is_epic"]) == ("Defect", False)

    def test_cannot_rename_type_to_epic(self, api_key_client, workspace, project):
        bug = linked_type(project, "Bug")

        response = api_key_client.patch(type_url(workspace, project, bug), {"name": " Epic"}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        bug.refresh_from_db()
        assert bug.name == "Bug"

    def test_delete_epic_type_follows_disable_rule(self, api_key_client, workspace, project, states):
        epic_type = ensure_epic_type(project)
        epic = Issue.objects.create(
            name="Epic 1", workspace=workspace, project=project, state=states["backlog"], type=epic_type
        )
        url = type_url(workspace, project, epic_type)

        assert api_key_client.delete(url).status_code == status.HTTP_400_BAD_REQUEST
        assert get_epic_type(project) == epic_type
        Issue.all_objects.filter(id=epic.id).delete()
        assert api_key_client.delete(url).status_code == status.HTTP_204_NO_CONTENT
        features = api_key_client.get(f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/features/")
        assert features.data["epics"] is False

    def test_delete_type_in_use_refused(self, api_key_client, workspace, project, states):
        bug = linked_type(project, "Bug")
        Issue.objects.create(name="Bug 1", workspace=workspace, project=project, state=states["backlog"], type=bug)

        assert api_key_client.delete(type_url(workspace, project, bug)).status_code == 400
        assert IssueType.objects.filter(id=bug.id).exists()

    def test_delete_unused_type(self, api_key_client, workspace, project):
        bug = linked_type(project, "Bug")

        assert api_key_client.delete(type_url(workspace, project, bug)).status_code == 204
        assert api_key_client.get(types_url(workspace, project)).json() == []

    def test_guest_cannot_create(self, guest_client, workspace, project):
        assert guest_client.get(types_url(workspace, project)).status_code == status.HTTP_200_OK
        response = guest_client.post(types_url(workspace, project), {"name": "Bug"}, format="json")

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert not IssueType.objects.filter(name="Bug").exists()

    def test_non_member_refused(self, api_key_client, workspace, other_project):
        assert api_key_client.get(types_url(workspace, other_project)).status_code == status.HTTP_403_FORBIDDEN

    def test_patch_rejects_non_object_body(self, api_key_client, workspace, project):
        bug = linked_type(project, "Bug")

        response = api_key_client.patch(type_url(workspace, project, bug), ["Epic"], format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_member_cannot_turn_epics_on_or_off(self, member_client, workspace, project):
        response = member_client.post(types_url(workspace, project), {"name": "Epic"}, format="json")

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert get_epic_type(project) is None

        epic_type = ensure_epic_type(project)
        response = member_client.delete(type_url(workspace, project, epic_type))

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert get_epic_type(project) == epic_type

    def test_member_still_manages_other_types(self, member_client, workspace, project):
        response = member_client.post(types_url(workspace, project), {"name": "Bug"}, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        bug = IssueType.objects.get(id=response.data["id"])
        assert member_client.delete(type_url(workspace, project, bug)).status_code == status.HTTP_204_NO_CONTENT

    @pytest.mark.parametrize("body", [{"is_default": True}, {"is_active": False}])
    def test_epic_type_cannot_be_default_or_inactive(self, api_key_client, workspace, project, body):
        epic_type = ensure_epic_type(project)

        response = api_key_client.patch(type_url(workspace, project, epic_type), body, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        epic_type.refresh_from_db()
        assert (epic_type.is_default, epic_type.is_active) == (False, True)
