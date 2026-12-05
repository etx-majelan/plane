# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status

from plane.db.models import Issue, IssueSubscriber, Project, ProjectMember, State, User, WorkspaceMember


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Kiln", identifier="KLN", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20, is_active=True)
    State.objects.create(name="Todo", project=project, workspace=workspace, group="backlog", default=True)
    return project


def url(workspace, project, issue):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/{issue.id}/subscribers/"


@pytest.mark.contract
@pytest.mark.django_db
class TestWorkItemSubscribers:
    def test_lists_subscriber_emails(self, api_key_client, workspace, project, create_user):
        issue = Issue.objects.create(name="Fix login", project=project, workspace=workspace, created_by=create_user)
        bo = User.objects.create(email="bo@example.com", username="bo")
        IssueSubscriber.objects.create(issue=issue, subscriber=bo, project=project, workspace=workspace)
        response = api_key_client.get(url(workspace, project, issue))
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == [{"email": "bo@example.com"}]

    def test_refuses_a_non_member(self, api_key_client, workspace, project, create_user):
        issue = Issue.objects.create(name="Fix login", project=project, workspace=workspace, created_by=create_user)
        ProjectMember.objects.filter(project=project, member=create_user).update(is_active=False)
        response = api_key_client.get(url(workspace, project, issue))
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_hides_emails_from_a_workspace_guest(self, api_key_client, workspace, project, create_user):
        issue = Issue.objects.create(name="Fix login", project=project, workspace=workspace, created_by=create_user)
        bo = User.objects.create(email="bo@example.com", username="bo")
        IssueSubscriber.objects.create(issue=issue, subscriber=bo, project=project, workspace=workspace)
        WorkspaceMember.objects.filter(workspace=workspace, member=create_user).update(role=5)
        ProjectMember.objects.filter(project=project, member=create_user).update(role=5)
        Project.objects.filter(pk=project.pk).update(guest_view_all_features=True)
        response = api_key_client.get(url(workspace, project, issue))
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == []
