# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status

from plane.majelan.models import Initiative, InitiativeLabel, InitiativeLabelAssociation


def labels_url(workspace):
    return f"/api/v1/workspaces/{workspace.slug}/initiatives/labels/"


def label_url(workspace, label):
    return f"{labels_url(workspace)}{label.id}/"


def initiative_labels_url(workspace, initiative):
    return f"/api/v1/workspaces/{workspace.slug}/initiatives/{initiative.id}/labels/"


@pytest.fixture
def initiative(workspace):
    return Initiative.objects.create(workspace=workspace, name="I")


@pytest.mark.contract
@pytest.mark.django_db
class TestInitiativeLabelCatalogue:
    def test_create_and_list(self, api_key_client, workspace):
        response = api_key_client.post(labels_url(workspace), {"name": "Q1", "color": "#f00"}, format="json")

        assert response.status_code == status.HTTP_201_CREATED, response.data
        data = response.json()
        assert data["name"] == "Q1"
        assert data["color"] == "#f00"
        assert data["workspace"] == str(workspace.id)
        assert data["deleted_at"] is None

        listing = api_key_client.get(labels_url(workspace))
        assert listing.status_code == status.HTTP_200_OK
        assert listing.json()["total_count"] == 1
        assert [label["id"] for label in listing.json()["results"]] == [data["id"]]

    def test_duplicate_name_is_400(self, api_key_client, workspace):
        InitiativeLabel.objects.create(workspace=workspace, name="Q1")

        response = api_key_client.post(labels_url(workspace), {"name": "Q1"}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "name" in response.json()
        assert InitiativeLabel.objects.filter(workspace=workspace).count() == 1

    def test_name_reusable_after_delete(self, api_key_client, workspace):
        InitiativeLabel.objects.create(workspace=workspace, name="Q1").delete()

        response = api_key_client.post(labels_url(workspace), {"name": "Q1"}, format="json")

        assert response.status_code == status.HTTP_201_CREATED, response.data

    def test_patch(self, api_key_client, workspace):
        label = InitiativeLabel.objects.create(workspace=workspace, name="Q1")
        InitiativeLabel.objects.create(workspace=workspace, name="Q2")

        response = api_key_client.patch(label_url(workspace, label), {"name": "Q1", "color": "#0f0"}, format="json")
        assert response.status_code == status.HTTP_200_OK, response.data
        assert response.json()["color"] == "#0f0"
        assert api_key_client.patch(label_url(workspace, label), {"name": "Q2"}, format="json").status_code == 400
        assert api_key_client.get(label_url(workspace, label)).json()["name"] == "Q1"

    def test_delete_removes_associations(self, api_key_client, workspace, initiative):
        label = InitiativeLabel.objects.create(workspace=workspace, name="Q1")
        InitiativeLabelAssociation.objects.create(initiative=initiative, label=label)

        assert api_key_client.delete(label_url(workspace, label)).status_code == status.HTTP_204_NO_CONTENT

        assert not InitiativeLabel.objects.filter(pk=label.pk).exists()
        assert not InitiativeLabelAssociation.objects.filter(label=label).exists()
        assert api_key_client.get(label_url(workspace, label)).status_code == status.HTTP_404_NOT_FOUND

    def test_labels_is_not_an_initiative_id(self, api_key_client, workspace, initiative):
        response = api_key_client.get(labels_url(workspace))

        assert response.status_code == status.HTTP_200_OK
        assert "results" in response.json()
        assert "label_ids" not in response.json()

    def test_guest_reads_member_writes(self, guest_client, member_client, workspace):
        assert guest_client.get(labels_url(workspace)).status_code == status.HTTP_200_OK
        assert guest_client.post(labels_url(workspace), {"name": "G"}, format="json").status_code == 403
        assert member_client.post(labels_url(workspace), {"name": "M"}, format="json").status_code == 201


@pytest.mark.contract
@pytest.mark.django_db
class TestInitiativeLabelLinks:
    def test_attach_list_detach(self, api_key_client, workspace, initiative):
        label = InitiativeLabel.objects.create(workspace=workspace, name="Q1")
        url = initiative_labels_url(workspace, initiative)
        body = {"label_ids": [str(label.id)]}

        response = api_key_client.post(url, body, format="json")
        assert response.status_code == status.HTTP_200_OK, response.data
        assert [item["id"] for item in response.json()] == [str(label.id)]
        assert api_key_client.post(url, body, format="json").status_code == status.HTTP_200_OK

        listing = api_key_client.get(url).json()
        assert listing["total_count"] == 1
        assert [item["id"] for item in listing["results"]] == [str(label.id)]
        detail = api_key_client.get(f"/api/v1/workspaces/{workspace.slug}/initiatives/{initiative.id}/").json()
        assert detail["label_ids"] == [str(label.id)]

        assert api_key_client.delete(url, body, format="json").status_code == status.HTTP_204_NO_CONTENT
        assert api_key_client.delete(url, body, format="json").status_code == status.HTTP_204_NO_CONTENT
        assert not InitiativeLabelAssociation.objects.filter(initiative=initiative).exists()

    def test_label_of_other_workspace_is_400(self, api_key_client, workspace, foreign_project, initiative):
        mine = InitiativeLabel.objects.create(workspace=workspace, name="Q1")
        foreign = InitiativeLabel.objects.create(workspace=foreign_project.workspace, name="Q1")

        response = api_key_client.post(
            initiative_labels_url(workspace, initiative),
            {"label_ids": [str(mine.id), str(foreign.id)]},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not InitiativeLabelAssociation.objects.filter(initiative=initiative).exists()
