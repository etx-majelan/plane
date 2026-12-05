# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest import mock

import pytest

from plane.db.models import ProjectMember, Webhook
from plane.majelan.sso import reactivate_suspended_memberships
from plane.tests.factories import ProjectFactory, ProjectMemberFactory, UserFactory, WorkspaceMemberFactory

SEND = "plane.majelan.members.webhook_send_task.delay"


def hook(workspace, project=True, is_active=True):
    url = f"https://kiln.example.com/api/plane/webhook/{Webhook.objects.count()}"
    return Webhook.objects.create(workspace=workspace, url=url, project=project, is_active=is_active)


def sent(delay):
    return [(c.kwargs["event"], c.kwargs["event_data"], c.kwargs["webhook_id"]) for c in delay.call_args_list]


@pytest.mark.unit
@pytest.mark.django_db
class TestMemberWebhook:
    def test_project_membership_change_reaches_each_project_webhook_once(self, django_capture_on_commit_callbacks):
        project = ProjectFactory()
        on, _off, _paused = hook(project.workspace), hook(project.workspace, project=False), hook(project.workspace, is_active=False)
        with mock.patch(SEND) as delay, django_capture_on_commit_callbacks(execute=True):
            ProjectMemberFactory(project=project, member=UserFactory(), role=15)
        assert sent(delay) == [("project_member", {"project_id": str(project.id), "project_identifier": project.identifier}, str(on.id))]

    def test_role_and_removal_send_and_preference_saves_do_not(self, django_capture_on_commit_callbacks):
        project = ProjectFactory()
        hook(project.workspace)
        pm = ProjectMemberFactory(project=project, member=UserFactory(), role=15)
        pm = ProjectMember.objects.get(id=pm.id)
        with mock.patch(SEND) as delay, django_capture_on_commit_callbacks(execute=True):
            pm.view_props = {"filters": {"x": 1}}
            pm.save()
        assert delay.call_count == 0
        with mock.patch(SEND) as delay, django_capture_on_commit_callbacks(execute=True):
            pm.role = 5
            pm.save()
            pm.delete()
        assert delay.call_count == 2

    def test_workspace_level_change_sends_null_project(self, django_capture_on_commit_callbacks):
        user = UserFactory()
        wm = WorkspaceMemberFactory(member=user, role=15, is_active=False)
        ProjectMemberFactory(project=ProjectFactory(workspace=wm.workspace), member=user, role=15, is_active=False)
        hook(wm.workspace)
        with mock.patch(SEND) as delay, django_capture_on_commit_callbacks(execute=True):
            reactivate_suspended_memberships(user)
        assert [d for _, d, _ in sent(delay)] == [{"project_id": None, "project_identifier": None}]

    def test_no_webhook_no_send(self, django_capture_on_commit_callbacks):
        with mock.patch(SEND) as delay, django_capture_on_commit_callbacks(execute=True):
            ProjectMemberFactory(project=ProjectFactory(), member=UserFactory(), role=15)
        assert delay.call_count == 0
