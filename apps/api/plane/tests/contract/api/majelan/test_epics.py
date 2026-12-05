# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json
from unittest import mock

import pytest
from django.utils import timezone
from rest_framework import status

from plane.bgtasks.deletion_task import soft_delete_related_objects
from plane.db.models import Issue, IssueAssignee, IssueLabel, Label, State, StateGroup
from plane.majelan.epic_type import ensure_epic_type, get_epic_type

ENVELOPE_KEYS = {
    "total_count",
    "next_cursor",
    "prev_cursor",
    "next_page_results",
    "prev_page_results",
    "count",
    "total_pages",
    "total_results",
    "results",
}


@pytest.fixture(autouse=True)
def activity():
    with (
        mock.patch("plane.majelan.api.epics.issue_activity") as issue_activity,
        mock.patch("plane.majelan.api.epics.model_activity"),
        mock.patch("plane.majelan.api.epics.base_host", return_value="http://testserver"),
    ):
        yield issue_activity


def epics_url(project):
    return f"/api/v1/workspaces/{project.workspace.slug}/projects/{project.id}/epics/"


def epic_url(project, epic):
    return f"{epics_url(project)}{epic.id}/"


def work_item_url(project, issue):
    return f"/api/v1/workspaces/{project.workspace.slug}/projects/{project.id}/work-items/{issue.id}/"


def children_url(project, epic):
    return f"{epic_url(project, epic)}issues/"


def make_issue(project, state, name="W", **kwargs):
    return Issue.objects.create(name=name, workspace=project.workspace, project=project, state=state, **kwargs)


def make_epic(project, state, name="E"):
    return make_issue(project, state, name=name, type=ensure_epic_type(project))


@pytest.mark.contract
@pytest.mark.django_db
class TestEpics:
    def test_create_epic_saves_sdk_write_fields(self, api_key_client, create_user, project, states, activity):
        ensure_epic_type(project)
        label = Label.objects.create(name="L", project=project, workspace=project.workspace)
        parent = make_issue(project, states["backlog"], name="P")

        response = api_key_client.post(
            epics_url(project),
            {
                "name": "E1",
                "state_id": str(states["started"].id),
                "assignee_ids": [str(create_user.id)],
                "label_ids": [str(label.id)],
                "parent_id": str(parent.id),
                "priority": "high",
            },
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED, response.data
        assert response.json()["type_id"] == str(get_epic_type(project).id)
        epic = Issue.objects.get(id=response.data["id"])
        assert epic.state_id == states["started"].id
        assert list(IssueAssignee.objects.filter(issue=epic).values_list("assignee_id", flat=True)) == [create_user.id]
        assert list(IssueLabel.objects.filter(issue=epic).values_list("label_id", flat=True)) == [label.id]
        assert epic.parent_id == parent.id
        assert epic.priority == "high"
        assert activity.delay.call_args.kwargs["type"] == "issue.activity.created"

        response = api_key_client.patch(
            epic_url(project, epic),
            {"state_id": str(states["completed"].id), "assignee_ids": [], "type_id": None},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK, response.data
        epic.refresh_from_db()
        assert epic.state_id == states["completed"].id
        assert not IssueAssignee.objects.filter(issue=epic).exists()
        assert epic.type_id == get_epic_type(project).id

    def test_create_epic_when_off_is_400(self, api_key_client, project, states):
        response = api_key_client.post(epics_url(project), {"name": "E1"}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert f"/projects/{project.id}/features/" in response.data["error"]
        assert "plan" not in response.data["error"]
        assert not Issue.objects.filter(project=project).exists()

    def test_list_returns_only_epics_in_envelope(self, api_key_client, project, states):
        epic = make_epic(project, states["backlog"])
        make_issue(project, states["backlog"])

        response = api_key_client.get(epics_url(project))

        assert response.status_code == status.HTTP_200_OK
        assert ENVELOPE_KEYS <= set(response.data)
        assert [item["id"] for item in response.json()["results"]] == [str(epic.id)]
        assert response.data["results"][0]["progress"]["total"] == 0
        assert response.data["total_count"] == 1

    def test_detail_of_plain_issue_is_404(self, api_key_client, project, states):
        ensure_epic_type(project)
        issue = make_issue(project, states["backlog"])

        assert api_key_client.get(epic_url(project, issue)).status_code == status.HTTP_404_NOT_FOUND
        assert api_key_client.patch(epic_url(project, issue), {"name": "X"}, format="json").status_code == 404
        assert api_key_client.delete(epic_url(project, issue)).status_code == 404
        assert Issue.objects.get(id=issue.id).name == "W"

    def test_delete_archived_epic(self, api_key_client, project, states):
        epic = make_epic(project, states["completed"])
        Issue.objects.filter(id=epic.id).update(archived_at=timezone.now().date())

        with (
            mock.patch("plane.api.views.issue.issue_activity"),
            mock.patch("plane.db.mixins.soft_delete_related_objects"),
        ):
            response = api_key_client.delete(epic_url(project, epic))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not Issue.objects.filter(id=epic.id).exists()

    def test_add_children_sets_parent_and_returns_bare_array(self, api_key_client, project, states):
        epic = make_epic(project, states["backlog"])
        a = make_issue(project, states["backlog"], name="A")
        b = make_issue(project, states["started"], name="B")

        response = api_key_client.post(
            children_url(project, epic), {"work_item_ids": [str(a.id), str(b.id)]}, format="json"
        )

        assert response.status_code == status.HTTP_200_OK, response.data
        assert isinstance(response.json(), list)
        assert sorted(item["id"] for item in response.json()) == sorted([str(a.id), str(b.id)])
        assert {Issue.objects.get(id=a.id).parent_id, Issue.objects.get(id=b.id).parent_id} == {epic.id}

        response = api_key_client.get(children_url(project, epic))

        assert response.status_code == status.HTTP_200_OK
        assert ENVELOPE_KEYS <= set(response.data)
        assert sorted(item["id"] for item in response.json()["results"]) == sorted([str(a.id), str(b.id)])
        for item in response.json()["results"]:
            assert "type_id" in item
            assert item["last_activity_at"]

    @pytest.mark.parametrize("bad", ["other_project", "epic", "self"])
    def test_add_child_from_other_project_is_400(self, api_key_client, project, other_project, states, bad):
        epic = make_epic(project, states["backlog"])
        valid = make_issue(project, states["backlog"], name="V")
        refused = {
            "other_project": lambda: Issue.objects.create(name="O", workspace=project.workspace, project=other_project),
            "epic": lambda: make_epic(project, states["backlog"], name="E2"),
            "self": lambda: epic,
        }[bad]()

        response = api_key_client.post(
            children_url(project, epic), {"work_item_ids": [str(valid.id), str(refused.id)]}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert Issue.objects.get(id=valid.id).parent_id is None
        assert Issue.objects.get(id=refused.id).parent_id is None

    def test_add_child_from_other_workspace_is_400(self, api_key_client, project, foreign_project, states):
        epic = make_epic(project, states["backlog"])
        foreign = Issue.objects.create(name="F", workspace=foreign_project.workspace, project=foreign_project)

        response = api_key_client.post(children_url(project, epic), {"work_item_ids": [str(foreign.id)]}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert Issue.objects.get(id=foreign.id).parent_id is None

    def test_epic_detail_has_progress(self, api_key_client, project, states):
        epic = make_epic(project, states["backlog"])
        make_issue(project, states["completed"], parent=epic)
        make_issue(project, states["started"], parent=epic)

        response = api_key_client.get(epic_url(project, epic))

        assert response.status_code == status.HTTP_200_OK
        assert response.data["progress"]["total"] == 2
        assert response.data["progress"]["completion"] == 0.5

    def test_delete_epic_keeps_children_unparented(self, api_key_client, project, states, activity):
        epic = make_epic(project, states["backlog"])
        a = make_issue(project, states["backlog"], name="A", parent=epic)
        b = make_issue(project, states["started"], name="B", parent=epic)

        with (
            mock.patch("plane.api.views.issue.issue_activity"),
            mock.patch("plane.db.mixins.soft_delete_related_objects"),
        ):
            response = api_key_client.delete(epic_url(project, epic))
        # The task upstream's delete enqueues, run here as the worker would.
        soft_delete_related_objects("db", "issue", epic.id)

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not Issue.objects.filter(id=epic.id).exists()
        assert {child.id: child.parent_id for child in Issue.objects.filter(id__in=[a.id, b.id])} == {
            a.id: None,
            b.id: None,
        }
        parent_changes = [
            call.kwargs for call in activity.delay.call_args_list if call.kwargs["issue_id"] in {str(a.id), str(b.id)}
        ]
        assert len(parent_changes) == 2
        assert all(json.loads(kwargs["requested_data"]) == {"parent": None} for kwargs in parent_changes)

    # celery runs the related-objects soft delete, which follows Issue.parent.
    @pytest.mark.parametrize("url", [epic_url, work_item_url])
    def test_delete_epic_keeps_children_with_celery(self, api_key_client, celery_eager, project, states, url):
        epic = make_epic(project, states["backlog"])
        child = make_issue(project, states["backlog"], parent=epic)

        response = api_key_client.delete(url(project, epic))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert Issue.objects.get(id=child.id).parent_id is None

    @pytest.mark.parametrize("url", [epic_url, work_item_url])
    def test_delete_epic_refused_keeps_children(self, member_client, project, states, url):
        epic = make_epic(project, states["backlog"])
        child = make_issue(project, states["backlog"], parent=epic)

        response = member_client.delete(url(project, epic))

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Issue.objects.get(id=child.id).parent_id == epic.id

    @pytest.mark.parametrize("method", ["post", "patch"])
    def test_epic_parent_cannot_be_an_epic(self, api_key_client, project, states, method):
        parent = make_epic(project, states["backlog"], name="P")
        if method == "post":
            body = {"name": "E1", "parent_id": str(parent.id)}
            response = api_key_client.post(epics_url(project), body, format="json")
        else:
            epic = make_epic(project, states["backlog"])
            response = api_key_client.patch(epic_url(project, epic), {"parent_id": str(parent.id)}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST, response.data
        assert not Issue.objects.filter(parent=parent).exists()

    def test_progress_ignores_triage_children(self, api_key_client, project, states):
        epic = make_epic(project, states["backlog"])
        triage = State.objects.create(
            name="Triage", group=StateGroup.TRIAGE.value, project=project, workspace=project.workspace
        )
        make_issue(project, states["completed"], parent=epic)
        make_issue(project, triage, parent=epic)

        response = api_key_client.get(epic_url(project, epic))

        assert response.data["progress"]["total"] == 1
