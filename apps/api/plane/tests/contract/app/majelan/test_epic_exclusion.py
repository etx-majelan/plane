# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status

from plane.db.models import Cycle, CycleIssue, Issue, Module, ModuleIssue
from plane.majelan.epic_type import ensure_epic_type

from .conftest import make_issue

P = "/api/workspaces/{slug}/projects/{pid}/"


@pytest.fixture
def urls(workspace, project, epic, plain, create_user):
    common = {"workspace": workspace, "project": project}
    cycle = Cycle.objects.create(name="C", owned_by=create_user, **common)
    module = Module.objects.create(name="M", **common)
    for issue in (epic, plain):
        CycleIssue.objects.create(cycle=cycle, issue=issue, **common)
        ModuleIssue.objects.create(module=module, issue=issue, **common)
    ids = {"slug": workspace.slug, "pid": project.id, "epic": epic.id, "plain": plain.id}
    return {
        "lists": [
            url.format(**ids, cycle=cycle.id, module=module.id)
            for url in [
                P + "issues/",
                P + "issues-detail/",
                P + "v2/issues/",
                P + "issues/list/?issues={epic},{plain}",
                P + "cycles/{cycle}/cycle-issues/",
                P + "modules/{module}/issues/",
                "/api/workspaces/{slug}/issues/",
            ]
        ],
        "pickers": [
            url.format(**ids)
            for url in [P + "search-issues/", P + "search-issues/?issue_relation=true&issue_id={plain}"]
        ],
        "issue": (P + "issues/{{}}/").format(**ids),
    }


@pytest.mark.contract
@pytest.mark.django_db
class TestEpicExclusion:
    def test_work_item_lists_leave_epics_out(self, session_client, urls, epic, plain):
        for url in urls["lists"]:
            response = session_client.get(url)

            assert response.status_code == status.HTTP_200_OK, (url, response.content)
            assert str(plain.id) in response.content.decode(), url
            assert str(epic.id) not in response.content.decode(), url

    def test_pickers_still_offer_epics(self, session_client, urls, epic):
        for url in urls["pickers"]:
            response = session_client.get(url)

            assert response.status_code == status.HTTP_200_OK, (url, response.content)
            assert str(epic.id) in response.content.decode(), url

    @pytest.mark.parametrize("route,expected", [("v2/issues/", "plain"), ("v2/epics/", "epic")])
    def test_paginated_counts_match_rows(self, session_client, workspace, project, epic, plain, route, expected):
        data = session_client.get(P.format(slug=workspace.slug, pid=project.id) + route).json()

        assert [str(row["id"]) for row in data["results"]] == [str({"plain": plain, "epic": epic}[expected].id)]
        assert data["total_results"] == 1


@pytest.mark.contract
@pytest.mark.django_db
class TestIssueUpdateGuard:
    # Upstream answers 405 to PUT on issues/<pk>/, so PATCH is the only update route.
    def test_type_is_not_changed_by_an_update(self, session_client, mock_celery, urls, plain, epic):
        response = session_client.patch(urls["issue"].format(plain.id), {"type": str(epic.type_id)}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "type" in response.json()
        plain.refresh_from_db()
        assert plain.type_id is None

    def test_unchanged_type_and_other_fields_still_update(self, session_client, mock_celery, urls, epic, plain):
        echoed = session_client.patch(urls["issue"].format(epic.id), {"type": str(epic.type_id)}, format="json")
        renamed = session_client.patch(urls["issue"].format(plain.id), {"name": "Q"}, format="json")

        assert (echoed.status_code, renamed.status_code) == (204, 204)
        plain.refresh_from_db()
        assert plain.name == "Q"

    @pytest.mark.parametrize("key", ["parent_id", "parent"])
    def test_epic_cannot_get_an_epic_parent(self, session_client, mock_celery, urls, project, states, epic, key):
        other = make_issue(project, states["backlog"], name="E2", type=ensure_epic_type(project))

        response = session_client.patch(urls["issue"].format(epic.id), {key: str(other.id)}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not Issue.objects.filter(parent=other).exists()

    def test_work_item_can_get_an_epic_parent(self, session_client, mock_celery, urls, epic, plain):
        response = session_client.patch(urls["issue"].format(plain.id), {"parent_id": str(epic.id)}, format="json")

        assert response.status_code == status.HTTP_204_NO_CONTENT
        plain.refresh_from_db()
        assert plain.parent_id == epic.id
