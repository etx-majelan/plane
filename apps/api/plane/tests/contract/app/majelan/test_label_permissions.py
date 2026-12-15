# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Contract tests: project members create labels in the app; only admins change or delete them (INFRA-81)."""

import pytest
from rest_framework import status

from plane.db.models import Label, ProjectMember, WorkspaceMember
from plane.tests.factories import ProjectFactory, ProjectMemberFactory

ADMIN, MEMBER, GUEST = 20, 15, 5


@pytest.fixture
def project(db, workspace, create_user):
    project = ProjectFactory(workspace=workspace, identifier="LP")
    ProjectMemberFactory(project=project, member=create_user, role=ADMIN)
    return project


def _set_role(project, user, role):
    WorkspaceMember.objects.filter(workspace=project.workspace, member=user).update(role=MEMBER)
    ProjectMember.objects.filter(project=project, member=user).update(role=role)


def _url(project):
    return f"/api/workspaces/{project.workspace.slug}/projects/{project.id}/issue-labels/"


@pytest.mark.contract
@pytest.mark.django_db
class TestLabelPermissions:
    @pytest.mark.parametrize(
        "role, expected", [(MEMBER, status.HTTP_201_CREATED), (GUEST, status.HTTP_403_FORBIDDEN)]
    )
    def test_create(self, session_client, project, create_user, role, expected):
        _set_role(project, create_user, role)

        response = session_client.post(_url(project), {"name": "feature", "color": "#00ff00"}, format="json")

        assert response.status_code == expected, response.data
        assert Label.objects.filter(project=project).count() == (1 if role == MEMBER else 0)

    def test_member_cannot_change_or_delete(self, session_client, project, create_user):
        label = Label.objects.create(name="bug", color="#ff0000", project=project)
        _set_role(project, create_user, MEMBER)
        url = f"{_url(project)}{label.id}/"

        responses = [session_client.patch(url, {"name": "renamed"}, format="json"), session_client.delete(url)]

        assert [r.status_code for r in responses] == [status.HTTP_403_FORBIDDEN] * 2
        label.refresh_from_db()
        assert label.name == "bug"
