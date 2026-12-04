# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest import mock

import pytest
from rest_framework import status

from plane.db.models import Issue, State, User, WorkspaceMember
from plane.majelan.models import Initiative, InitiativeProject, InitiativeWorkItem

ENVELOPE_KEYS = {
    "total_count",
    "next_cursor",
    "prev_cursor",
    "next_page_results",
    "prev_page_results",
    "count",
    "total_pages",
    "total_results",
}


def initiatives_url(workspace):
    return f"/api/v1/workspaces/{workspace.slug}/initiatives/"


def initiative_url(workspace, initiative):
    return f"{initiatives_url(workspace)}{initiative.id}/"


def make_initiative(workspace, name="I", **kwargs):
    return Initiative.objects.create(workspace=workspace, name=name, **kwargs)


def make_issue(project, state, name="W", **kwargs):
    return Issue.objects.create(name=name, workspace=project.workspace, project=project, state=state, **kwargs)


@pytest.mark.contract
@pytest.mark.django_db
class TestInitiatives:
    def test_create_minimal(self, api_key_client, workspace):
        response = api_key_client.post(initiatives_url(workspace), {"name": "I1"}, format="json")

        assert response.status_code == status.HTTP_201_CREATED, response.data
        data = response.json()
        assert data["state"] == "DRAFT"
        assert data["logo_props"] == {}
        assert data["workspace"] == str(workspace.id)
        assert data["progress"]["total"] == 0
        assert data["project_ids"] == []
        assert data["label_ids"] == []

    def test_description_is_text_for_the_sdk(self, api_key_client, workspace):
        response = api_key_client.post(initiatives_url(workspace), {"name": "I1"}, format="json")
        assert response.json()["description"] is None

        url = f"{initiatives_url(workspace)}{response.json()['id']}/"
        response = api_key_client.patch(url, {"description": {"type": "doc"}}, format="json")

        assert response.status_code == status.HTTP_200_OK, response.data
        assert response.json()["description"] is None

    def test_create_full(self, api_key_client, workspace, member_client):
        lead = User.objects.get(email="member@plane.so")
        body = {
            "name": "I1",
            "start_date": "2027-01-05",
            "end_date": "2027-03-30",
            "state": "ACTIVE",
            "lead": str(lead.id),
        }

        response = api_key_client.post(initiatives_url(workspace), body, format="json")

        assert response.status_code == status.HTTP_201_CREATED, response.data
        assert {key: response.json()[key] for key in body} == body

    def test_end_before_start_is_400(self, api_key_client, workspace):
        response = api_key_client.post(
            initiatives_url(workspace),
            {"name": "I1", "start_date": "2027-03-30", "end_date": "2027-01-05"},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

        initiative = make_initiative(workspace, start_date="2027-03-30")
        response = api_key_client.patch(
            initiative_url(workspace, initiative), {"end_date": "2027-01-05"}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        initiative.refresh_from_db()
        assert initiative.end_date is None

    def test_unknown_state_is_400(self, api_key_client, workspace):
        response = api_key_client.post(initiatives_url(workspace), {"name": "I1", "state": "DONE"}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not Initiative.objects.exists()

    def test_lead_outside_workspace_is_400(self, api_key_client, workspace):
        outsider = User.objects.create(email="outsider@plane.so", username="outsider")
        suspended = User.objects.create(email="suspended@plane.so", username="suspended")
        WorkspaceMember.objects.create(workspace=workspace, member=suspended, role=15, is_active=False)

        for user in (outsider, suspended):
            response = api_key_client.post(
                initiatives_url(workspace), {"name": "I1", "lead": str(user.id)}, format="json"
            )
            assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not Initiative.objects.exists()

    def test_list_envelope_and_order(self, api_key_client, workspace):
        initiatives = [make_initiative(workspace, name=f"I{i}") for i in range(3)]

        response = api_key_client.get(initiatives_url(workspace))

        assert response.status_code == status.HTTP_200_OK
        assert ENVELOPE_KEYS <= set(response.data)
        assert [item["id"] for item in response.json()["results"]] == [str(i.id) for i in reversed(initiatives)]

    def test_guest_reads_but_cannot_write(self, guest_client, workspace):
        initiative = make_initiative(workspace)

        assert guest_client.get(initiatives_url(workspace)).status_code == status.HTTP_200_OK
        assert guest_client.get(initiative_url(workspace, initiative)).status_code == status.HTTP_200_OK
        assert guest_client.post(initiatives_url(workspace), {"name": "I2"}, format="json").status_code == 403
        url = initiative_url(workspace, initiative)
        assert guest_client.patch(url, {"name": "X"}, format="json").status_code == 403
        assert guest_client.delete(url).status_code == 403
        initiative.refresh_from_db()
        assert (initiative.name, initiative.deleted_at) == ("I", None)

    def test_progress_ignores_projects_caller_cannot_see(
        self, api_key_client, workspace, project, states, other_project
    ):
        other_state = State.objects.create(name="S", group="started", project=other_project, workspace=workspace)
        initiative = make_initiative(workspace)
        InitiativeWorkItem.objects.create(initiative=initiative, issue=make_issue(project, states["completed"]))
        InitiativeWorkItem.objects.create(initiative=initiative, issue=make_issue(other_project, other_state))
        InitiativeProject.objects.create(initiative=initiative, project=project)
        InitiativeProject.objects.create(initiative=initiative, project=other_project)

        response = api_key_client.get(initiative_url(workspace, initiative))

        assert response.status_code == status.HTTP_200_OK
        assert response.data["progress"]["total"] == 1
        assert response.data["progress"]["completion"] == 1.0
        assert response.data["project_ids"] == [str(project.id)]

    def test_restricted_guest_progress_counts_own_work_items(self, guest_client, workspace, project, states):
        guest = User.objects.get(email="guest@plane.so")
        initiative = make_initiative(workspace)
        InitiativeWorkItem.objects.create(initiative=initiative, issue=make_issue(project, states["completed"]))
        own = make_issue(project, states["started"])
        # save() resets created_by to the request user, None in tests.
        Issue.objects.filter(id=own.id).update(created_by=guest)
        InitiativeWorkItem.objects.create(initiative=initiative, issue=own)

        response = guest_client.get(initiative_url(workspace, initiative))

        assert response.data["progress"]["total"] == 1
        assert response.data["progress"]["started"] == 1

        project.guest_view_all_features = True
        project.save()
        assert guest_client.get(initiative_url(workspace, initiative)).data["progress"]["total"] == 2

    def test_external_id_lookup(self, api_key_client, workspace):
        make_initiative(workspace, name="Other", external_source="jira", external_id="ABC-2")
        initiative = make_initiative(workspace, external_source="jira", external_id="ABC-1")

        response = api_key_client.get(initiatives_url(workspace), {"external_source": "jira", "external_id": "ABC-1"})

        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.json()["results"]] == [str(initiative.id)]

    def test_delete_is_soft(self, api_key_client, workspace):
        initiative = make_initiative(workspace)

        with mock.patch("plane.db.mixins.soft_delete_related_objects"):
            response = api_key_client.delete(initiative_url(workspace, initiative))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert Initiative.all_objects.get(id=initiative.id).deleted_at is not None
        assert api_key_client.get(initiative_url(workspace, initiative)).status_code == status.HTTP_404_NOT_FOUND

    def test_description_html_is_sanitised_and_stripped(self, api_key_client, workspace):
        response = api_key_client.post(
            initiatives_url(workspace),
            {"name": "I1", "description_html": "<p>Goal</p><script>alert(1)</script>", "description_stripped": "x"},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED, response.data
        assert "script" not in response.json()["description_html"]
        assert response.json()["description"] == "Goal"
        assert response.json()["description_stripped"] == "Goal"

        url = initiative_url(workspace, Initiative.objects.get(id=response.json()["id"]))
        response = api_key_client.patch(url, {"description_html": '<p onclick="x()">Next</p>'}, format="json")

        assert response.status_code == status.HTTP_200_OK, response.data
        assert "onclick" not in response.json()["description_html"]
        assert response.json()["description"] == "Next"

    @pytest.mark.parametrize("query", [{"external_id": "ABC-1"}, {"external_source": "jira"}])
    def test_external_lookup_needs_both_keys(self, api_key_client, workspace, query):
        make_initiative(workspace, external_source="jira", external_id="ABC-1")

        response = api_key_client.get(initiatives_url(workspace), query)

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "external_source" in response.data["error"]
