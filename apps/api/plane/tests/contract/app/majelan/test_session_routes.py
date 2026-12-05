# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Issue, State
from plane.majelan.epic_type import ensure_epic_type
from plane.majelan.models import (
    Initiative,
    InitiativeLabel,
    InitiativeLabelAssociation,
    InitiativeProject,
    InitiativeWorkItem,
)


def make_issue(project, state, name="W", **kwargs):
    return Issue.objects.create(name=name, workspace=project.workspace, project=project, state=state, **kwargs)


@pytest.fixture
def v1_client(api_token):
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=api_token.token)
    return client


@pytest.fixture
def data(workspace, project, states):
    """An initiative linking a project, an epic with a child, a work item and a label"""
    epic = make_issue(project, states["started"], name="E", type=ensure_epic_type(project))
    make_issue(project, states["completed"], name="C", parent=epic)
    work_item = make_issue(project, states["backlog"])
    initiative = Initiative.objects.create(workspace=workspace, name="I")
    label = InitiativeLabel.objects.create(workspace=workspace, name="Q1")
    InitiativeLabelAssociation.objects.create(initiative=initiative, label=label)
    InitiativeProject.objects.create(initiative=initiative, project=project)
    for issue in (epic, work_item):
        InitiativeWorkItem.objects.create(initiative=initiative, issue=issue)
    return {"initiative": initiative, "label": label, "epic": epic, "work_item": work_item}


# (session route, v1 twin), formatted with slug, pid, iid, lid
GET_ROUTES = [
    ("features/", "features/"),
    ("projects/{pid}/features/", "projects/{pid}/features/"),
    ("projects/{pid}/epics-progress/", "projects/{pid}/epics/"),
    ("initiatives/", "initiatives/"),
    ("initiatives/labels/", "initiatives/labels/"),
    ("initiatives/labels/{lid}/", "initiatives/labels/{lid}/"),
    ("initiatives/{iid}/", "initiatives/{iid}/"),
    ("initiatives/{iid}/projects/", "initiatives/{iid}/projects/"),
    ("initiatives/{iid}/work-items/", "initiatives/{iid}/work-items/"),
    ("initiatives/{iid}/epics/", "initiatives/{iid}/epics/"),
    ("initiatives/{iid}/labels/", "initiatives/{iid}/labels/"),
]


def url(prefix, route, workspace, project=None, data=None):
    ids = {"pid": project.id if project else None}
    if data:
        ids.update(iid=data["initiative"].id, lid=data["label"].id)
    return f"/api/{prefix}workspaces/{workspace.slug}/" + route.format(**ids)


def session_url(route, workspace, project=None, data=None):
    return url("", route, workspace, project, data)


def v1_url(route, workspace, project=None, data=None):
    return url("v1/", route, workspace, project, data)


@pytest.mark.contract
@pytest.mark.django_db
class TestSessionRoutes:
    @pytest.mark.parametrize("route,v1_route", GET_ROUTES)
    def test_get_matches_v1(self, session_client, v1_client, workspace, project, data, route, v1_route):
        response = session_client.get(session_url(route, workspace, project, data))

        assert response.status_code == status.HTTP_200_OK, response.content
        assert response.json() == v1_client.get(v1_url(v1_route, workspace, project, data)).json()

    def test_epics_progress_counts_children(self, session_client, workspace, project, data):
        response = session_client.get(session_url("projects/{pid}/epics-progress/", workspace, project))

        assert [e["id"] for e in response.json()["results"]] == [str(data["epic"].id)]
        assert response.json()["results"][0]["progress"]["total"] == 1

    def test_epics_progress_is_read_only(self, session_client, workspace, project, states):
        response = session_client.post(
            session_url("projects/{pid}/epics-progress/", workspace, project), {"name": "E"}, format="json"
        )

        assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED

    @pytest.mark.parametrize("route,_", GET_ROUTES)
    def test_unauthenticated_is_401(self, workspace, project, data, route, _):
        response = APIClient().get(session_url(route, workspace, project, data))

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_writes(self, session_client, workspace, project, data):
        response = session_client.post(session_url("initiatives/", workspace), {"name": "I2"}, format="json")
        assert response.status_code == status.HTTP_201_CREATED, response.content
        assert response.data["name"] == "I2"

        response = session_client.post(session_url("initiatives/labels/", workspace), {"name": "Q2"}, format="json")
        assert response.status_code == status.HTTP_201_CREATED, response.content

        detail = session_url("initiatives/{iid}/", workspace, project, data)
        response = session_client.patch(detail, {"name": "Renamed"}, format="json")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["name"] == "Renamed"

        epics = session_url("initiatives/{iid}/epics/", workspace, project, data)
        response = session_client.delete(epics, {"epic_ids": [str(data["epic"].id)]}, format="json")
        assert response.status_code == status.HTTP_204_NO_CONTENT
        response = session_client.post(epics, {"epic_ids": [str(data["epic"].id)]}, format="json")
        assert response.status_code == status.HTTP_200_OK
        # epics_only kept: a plain work item is refused on the epics route.
        response = session_client.post(epics, {"epic_ids": [str(data["work_item"].id)]}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

        response = session_client.patch(
            session_url("projects/{pid}/features/", workspace, project), {"epics": True}, format="json"
        )
        assert response.status_code == status.HTTP_200_OK, response.content

    def test_hides_invisible_project_items(self, session_client, workspace, project, states, other_project):
        other_state = State.objects.create(name="S", group="started", project=other_project, workspace=workspace)
        initiative = Initiative.objects.create(workspace=workspace, name="I")
        visible = make_issue(project, states["completed"])
        InitiativeWorkItem.objects.create(initiative=initiative, issue=visible)
        InitiativeWorkItem.objects.create(initiative=initiative, issue=make_issue(other_project, other_state))
        InitiativeProject.objects.create(initiative=initiative, project=project)
        InitiativeProject.objects.create(initiative=initiative, project=other_project)
        base = f"/api/workspaces/{workspace.slug}/initiatives/{initiative.id}/"

        items = session_client.get(f"{base}work-items/").json()
        assert [item["id"] for item in items["results"]] == [str(visible.id)]
        assert items["total_count"] == 1

        detail = session_client.get(base)
        assert detail.data["progress"]["total"] == 1
        assert detail.data["progress"]["completion"] == 1.0
        assert detail.data["project_ids"] == [str(project.id)]


@pytest.mark.contract
@pytest.mark.django_db
@pytest.mark.parametrize("prefix", ["", "v1/"])
class TestInitiativeWorkItemFilter:
    @pytest.fixture
    def caller(self, prefix, session_client, v1_client):
        return v1_client if prefix else session_client

    def test_lists_initiatives_linking_the_item(self, caller, prefix, workspace, project, states):
        item, other = make_issue(project, states["backlog"]), make_issue(project, states["backlog"])
        linking = Initiative.objects.create(workspace=workspace, name="A")
        InitiativeWorkItem.objects.create(initiative=linking, issue=item)
        InitiativeWorkItem.objects.create(
            initiative=Initiative.objects.create(workspace=workspace, name="B"), issue=other
        )
        Initiative.objects.create(workspace=workspace, name="C")

        response = caller.get(url(prefix, "initiatives/", workspace), {"work_item": str(item.id)})

        assert response.status_code == status.HTTP_200_OK
        assert [i["id"] for i in response.json()["results"]] == [str(linking.id)]

    def test_item_caller_cannot_see_lists_none(self, caller, prefix, workspace, other_project):
        hidden = make_issue(other_project, None)
        InitiativeWorkItem.objects.create(
            initiative=Initiative.objects.create(workspace=workspace, name="A"), issue=hidden
        )

        response = caller.get(url(prefix, "initiatives/", workspace), {"work_item": str(hidden.id)})

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["results"] == []

    def test_malformed_id_is_400(self, caller, prefix, workspace):
        response = caller.get(url(prefix, "initiatives/", workspace), {"work_item": "nope"})

        assert response.status_code == status.HTTP_400_BAD_REQUEST
