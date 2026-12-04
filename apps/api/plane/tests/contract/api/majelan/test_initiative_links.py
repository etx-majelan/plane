# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status

from plane.db.models import Issue
from plane.majelan.epic_type import ensure_epic_type
from plane.majelan.models import Initiative, InitiativeProject, InitiativeWorkItem


def links_url(workspace, initiative, route):
    return f"/api/v1/workspaces/{workspace.slug}/initiatives/{initiative.id}/{route}/"


def make_issue(project, state=None, name="W", **kwargs):
    return Issue.objects.create(name=name, workspace=project.workspace, project=project, state=state, **kwargs)


@pytest.fixture
def initiative(workspace):
    return Initiative.objects.create(workspace=workspace, name="I")


def linked_ids(initiative):
    return sorted(
        str(i) for i in InitiativeWorkItem.objects.filter(initiative=initiative).values_list("issue_id", flat=True)
    )


@pytest.mark.contract
@pytest.mark.django_db
class TestInitiativeLinks:
    def test_add_work_items_returns_all_requested(self, api_key_client, workspace, project, states, initiative):
        a, b = make_issue(project, states["backlog"]), make_issue(project, states["backlog"])
        url = links_url(workspace, initiative, "work-items")
        assert api_key_client.post(url, {"work_item_ids": [str(a.id)]}, format="json").status_code == 200

        response = api_key_client.post(url, {"work_item_ids": [str(a.id), str(b.id)]}, format="json")

        assert response.status_code == status.HTTP_200_OK, response.data
        assert sorted(item["id"] for item in response.json()) == sorted([str(a.id), str(b.id)])
        assert linked_ids(initiative) == sorted([str(a.id), str(b.id)])

    def test_delete_unlinked_ids_is_204(self, api_key_client, workspace, project, states, initiative):
        c = make_issue(project, states["backlog"])
        url = links_url(workspace, initiative, "work-items")

        response = api_key_client.delete(url, {"work_item_ids": [str(c.id)]}, format="json")
        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert api_key_client.delete(url).status_code == status.HTTP_204_NO_CONTENT

    def test_delete_then_post_like_mcp(self, api_key_client, workspace, project, states, initiative):
        a = make_issue(project, states["backlog"])
        other = Initiative.objects.create(workspace=workspace, name="Other")
        InitiativeWorkItem.objects.create(initiative=other, issue=a)
        url = links_url(workspace, initiative, "work-items")
        body = {"work_item_ids": [str(a.id)]}
        api_key_client.post(url, body, format="json")

        assert api_key_client.delete(url, body, format="json").status_code == status.HTTP_204_NO_CONTENT
        assert linked_ids(initiative) == []
        assert api_key_client.post(url, body, format="json").status_code == status.HTTP_200_OK

        assert linked_ids(initiative) == [str(a.id)]
        assert InitiativeWorkItem.all_objects.filter(initiative=initiative).count() == 2
        assert linked_ids(other) == [str(a.id)]

    def test_epics_route_shares_table(self, api_key_client, workspace, project, states, initiative):
        e = make_issue(project, states["backlog"], type=ensure_epic_type(project))
        w = make_issue(project, states["backlog"])
        epics_url = links_url(workspace, initiative, "epics")

        response = api_key_client.post(epics_url, {"epic_ids": [str(e.id)]}, format="json")
        assert response.status_code == status.HTTP_200_OK, response.data
        assert api_key_client.post(epics_url, {"epic_ids": [str(w.id)]}, format="json").status_code == 400
        api_key_client.post(
            links_url(workspace, initiative, "work-items"), {"work_item_ids": [str(w.id)]}, format="json"
        )

        work_items = api_key_client.get(links_url(workspace, initiative, "work-items")).json()
        assert sorted(item["id"] for item in work_items["results"]) == sorted([str(e.id), str(w.id)])
        epics = api_key_client.get(epics_url).json()
        assert [item["id"] for item in epics["results"]] == [str(e.id)]

    def test_link_issue_from_other_workspace_is_400(
        self, api_key_client, workspace, project, states, foreign_project, initiative
    ):
        a = make_issue(project, states["backlog"])
        foreign = make_issue(foreign_project)

        response = api_key_client.post(
            links_url(workspace, initiative, "work-items"),
            {"work_item_ids": [str(a.id), str(foreign.id)]},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert linked_ids(initiative) == []

    def test_link_issue_from_invisible_project_is_400(self, api_key_client, workspace, other_project, initiative):
        hidden = make_issue(other_project)

        response = api_key_client.post(
            links_url(workspace, initiative, "work-items"), {"work_item_ids": [str(hidden.id)]}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert linked_ids(initiative) == []

    def test_malformed_id_is_400(self, api_key_client, workspace, project, states, initiative):
        a = make_issue(project, states["backlog"])

        response = api_key_client.post(
            links_url(workspace, initiative, "work-items"), {"work_item_ids": [str(a.id), "nope"]}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert linked_ids(initiative) == []

    def test_list_hides_invisible_project_items(
        self, api_key_client, workspace, project, states, other_project, initiative
    ):
        visible = make_issue(project, states["backlog"])
        hidden = make_issue(other_project)
        for issue in (visible, hidden):
            InitiativeWorkItem.objects.create(initiative=initiative, issue=issue)

        response = api_key_client.get(links_url(workspace, initiative, "work-items"))

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert [item["id"] for item in data["results"]] == [str(visible.id)]
        assert data["total_count"] == 1

    def test_projects_link_and_unlink(self, api_key_client, workspace, project, other_project, initiative):
        url = links_url(workspace, initiative, "projects")

        response = api_key_client.post(url, {"project_ids": [str(project.id)]}, format="json")
        assert response.status_code == status.HTTP_200_OK, response.data
        assert [p["id"] for p in response.json()] == [str(project.id)]
        assert api_key_client.post(url, {"project_ids": [str(other_project.id)]}, format="json").status_code == 400

        data = api_key_client.get(url).json()
        assert data["total_count"] == 1
        assert [p["id"] for p in data["results"]] == [str(project.id)]

        assert api_key_client.delete(url, {"project_ids": [str(project.id)]}, format="json").status_code == 204
        assert not InitiativeProject.objects.filter(initiative=initiative).exists()

    def test_missing_initiative_is_404(self, api_key_client, workspace, initiative):
        url = links_url(workspace, initiative, "work-items")
        assert api_key_client.get(url).status_code == status.HTTP_200_OK
        initiative.delete()

        assert api_key_client.get(url).status_code == status.HTTP_404_NOT_FOUND
