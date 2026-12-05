# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status

from plane.db.models import Issue, IssueActivity
from plane.majelan.epic_type import EPIC_PARENT_ERROR, ensure_epic_type

from .conftest import make_issue

P = "/api/workspaces/{slug}/projects/{pid}/"


def detail_urls(issue):
    return [
        (P + "issues/{id}/").format(slug=issue.workspace.slug, pid=issue.project_id, id=issue.id),
        f"/api/workspaces/{issue.workspace.slug}/work-items/{issue.project.identifier}-{issue.sequence_id}/",
    ]


@pytest.mark.contract
@pytest.mark.django_db
class TestEpicFlag:
    def test_detail_payloads_carry_the_type(self, session_client, mock_celery, epic, plain):
        for issue, is_epic, type_id in [(epic, True, str(epic.type_id)), (plain, False, None)]:
            for url in detail_urls(issue):
                response = session_client.get(url)

                assert response.status_code == status.HTTP_200_OK, (url, response.content)
                data = response.json()
                assert (data["is_epic"], data["type_id"]) == (is_epic, type_id), url

    def test_update_cannot_send_another_type_id(self, session_client, celery_eager, epic, plain):
        url = detail_urls(plain)[0]

        changed = session_client.patch(url, {"type_id": str(epic.type_id)}, format="json")
        echoed = session_client.patch(url, {"type_id": None, "name": "Q"}, format="json")

        assert changed.status_code == status.HTTP_400_BAD_REQUEST
        assert "type_id" in changed.json()
        assert echoed.status_code == status.HTTP_204_NO_CONTENT
        plain.refresh_from_db()
        assert (plain.type_id, plain.name) == (None, "Q")
        assert not IssueActivity.objects.filter(issue=plain, field="type").exists()


@pytest.mark.contract
@pytest.mark.django_db
class TestSubIssuesUnderAnEpic:
    def post(self, client, parent, children):
        url = (P + "issues/{id}/sub-issues/").format(slug=parent.workspace.slug, pid=parent.project_id, id=parent.id)
        return client.post(url, {"sub_issue_ids": [str(child.id) for child in children]}, format="json")

    def test_epic_child_is_refused(self, session_client, mock_celery, project, states, epic, plain):
        other = make_issue(project, states["backlog"], name="E2", type=ensure_epic_type(project))

        response = self.post(session_client, epic, [plain, other])

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.json() == EPIC_PARENT_ERROR
        assert not Issue.objects.filter(parent=epic).exists()

    def test_work_item_child_is_accepted(self, session_client, mock_celery, epic, plain):
        response = self.post(session_client, epic, [plain])

        assert response.status_code == status.HTTP_200_OK, response.content
        plain.refresh_from_db()
        assert plain.parent_id == epic.id
