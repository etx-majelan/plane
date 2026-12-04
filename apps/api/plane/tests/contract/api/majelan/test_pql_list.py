# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status

from plane.db.models import Issue
from plane.majelan.epic_type import ensure_epic_type


def list_url(project):
    return f"/api/v1/workspaces/{project.workspace.slug}/projects/{project.id}/work-items/"


def make_issue(project, state, name, **kwargs):
    return Issue.objects.create(name=name, workspace=project.workspace, project=project, state=state, **kwargs)


def names(response):
    return sorted(item["name"] for item in response.json()["results"])


@pytest.mark.contract
@pytest.mark.django_db
class TestPQLList:
    def test_pql_type_lists_epics(self, api_key_client, project, states):
        epic_type = ensure_epic_type(project)
        make_issue(project, states["backlog"], "E1", type=epic_type)
        make_issue(project, states["backlog"], "W1")

        response = api_key_client.get(list_url(project), {"pql": f'type = "{epic_type.id}"'})

        assert response.status_code == status.HTTP_200_OK, response.data
        assert names(response) == ["E1"]
        assert response.json()["total_count"] == 1

    def test_pql_child_of_lists_children(self, api_key_client, project, states):
        epic = make_issue(project, states["backlog"], "E1", type=ensure_epic_type(project))
        make_issue(project, states["backlog"], "C1", parent=epic)
        make_issue(project, states["backlog"], "C2", parent=epic)
        make_issue(project, states["backlog"], "W1")

        response = api_key_client.get(list_url(project), {"pql": f'childOf("{project.identifier}-{epic.sequence_id}")'})

        assert response.status_code == status.HTTP_200_OK, response.data
        assert names(response) == ["C1", "C2"]

    def test_unknown_pql_keeps_upstream_400(self, api_key_client, project):
        response = api_key_client.get(list_url(project), {"pql": 'state = "x"'})

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["unsupported_parameters"] == ["pql"]

    def test_pql_with_filters_keeps_upstream_400(self, api_key_client, project):
        epic_type = ensure_epic_type(project)

        response = api_key_client.get(list_url(project), {"pql": f'type = "{epic_type.id}"', "filters": "{}"})

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["unsupported_parameters"] == ["pql", "filters"]
