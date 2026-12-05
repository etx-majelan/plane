# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import ProjectMember, User, WorkspaceMember
from plane.majelan.epic_type import ensure_epic_type

from .conftest import make_issue

URL = "/api/workspaces/{slug}/projects/{pid}/issues/{issue}/type/"


def switch(client, issue, is_epic):
    url = URL.format(slug=issue.workspace.slug, pid=issue.project_id, issue=issue.id)
    return client.patch(url, {"is_epic": is_epic}, format="json")


@pytest.mark.contract
@pytest.mark.django_db
class TestIssueTypeSwitch:
    def test_to_epic_sets_the_epic_type(self, session_client, mock_celery, project, plain):
        epic_type = ensure_epic_type(project)

        response = switch(session_client, plain, True)

        assert response.status_code == status.HTTP_200_OK, response.content
        assert response.json() == {"id": str(plain.id), "type_id": str(epic_type.id), "is_epic": True}
        plain.refresh_from_db()
        assert plain.type_id == epic_type.id

    def test_back_to_work_item_clears_the_type(self, session_client, mock_celery, epic):
        response = switch(session_client, epic, False)

        assert response.status_code == status.HTTP_200_OK, response.content
        assert response.json() == {"id": str(epic.id), "type_id": None, "is_epic": False}
        epic.refresh_from_db()
        assert epic.type_id is None

    def test_refused_when_epics_are_off(self, session_client, mock_celery, other_project, create_user, states):
        ProjectMember.objects.create(project=other_project, member=create_user, role=20, is_active=True)
        item = make_issue(other_project, states["backlog"])

        response = switch(session_client, item, True)

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "upgrade" not in response.content.decode().lower()
        item.refresh_from_db()
        assert item.type_id is None

    def test_refused_when_the_parent_is_an_epic(self, session_client, mock_celery, project, states, epic):
        child = make_issue(project, states["backlog"], parent=epic)

        assert switch(session_client, child, True).status_code == status.HTTP_400_BAD_REQUEST
        child.refresh_from_db()
        assert child.type_id is None

    def test_refused_with_an_epic_child(self, session_client, mock_celery, project, states, plain):
        make_issue(project, states["backlog"], type=ensure_epic_type(project), parent=plain)

        assert switch(session_client, plain, True).status_code == status.HTTP_400_BAD_REQUEST
        plain.refresh_from_db()
        assert plain.type_id is None

    @pytest.mark.parametrize("value", ["true", 1, None])
    def test_is_epic_must_be_a_boolean(self, session_client, mock_celery, project, plain, value):
        ensure_epic_type(project)

        assert switch(session_client, plain, value).status_code == status.HTTP_400_BAD_REQUEST

    def test_guest_is_forbidden(self, mock_celery, project, states):
        ensure_epic_type(project)
        guest = User.objects.create(email="guest@plane.so", username="guest", first_name="G", last_name="G")
        WorkspaceMember.objects.create(workspace=project.workspace, member=guest, role=5)
        ProjectMember.objects.create(project=project, member=guest, role=5, is_active=True)
        # Even on a work item the guest created.
        item = make_issue(project, states["backlog"], created_by=guest)
        client = APIClient()
        client.force_authenticate(user=guest)

        assert switch(client, item, True).status_code == status.HTTP_403_FORBIDDEN
        item.refresh_from_db()
        assert item.type_id is None

    def test_change_shows_in_history(self, session_client, celery_eager, plain):
        ensure_epic_type(plain.project)
        switch(session_client, plain, True)
        history = URL.format(slug=plain.workspace.slug, pid=plain.project_id, issue=plain.id).replace(
            "type/", "history/"
        )

        rows = session_client.get(history, {"activity_type": "issue-property"}).json()

        assert any(row.get("field") == "type" and row.get("new_value") == "Epic" for row in rows), rows
