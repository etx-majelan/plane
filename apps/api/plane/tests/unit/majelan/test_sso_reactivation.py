# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest import mock

import pytest

from plane.authentication.adapter.oauth import OauthAdapter
from plane.db.models import ProjectMember, WorkspaceMember
from plane.majelan.sso import reactivate_suspended_memberships
from plane.tests.factories import ProjectFactory, ProjectMemberFactory, UserFactory, WorkspaceMemberFactory


@pytest.mark.unit
@pytest.mark.django_db
class TestSsoReactivation:
    def test_lifts_workspace_suspension_and_its_projects(self):
        user = UserFactory()
        wm = WorkspaceMemberFactory(member=user, role=15, is_active=False)
        project = ProjectFactory(workspace=wm.workspace)
        pm = ProjectMemberFactory(project=project, member=user, role=15, is_active=False)

        assert reactivate_suspended_memberships(user) == 1
        assert WorkspaceMember.objects.get(id=wm.id).is_active
        assert ProjectMember.objects.get(id=pm.id).is_active

    def test_keeps_project_removals_in_active_workspaces(self):
        user = UserFactory()
        wm = WorkspaceMemberFactory(member=user, role=15, is_active=True)
        pm = ProjectMemberFactory(project=ProjectFactory(workspace=wm.workspace), member=user, role=15, is_active=False)

        assert reactivate_suspended_memberships(user) == 0
        assert not ProjectMember.objects.get(id=pm.id).is_active

    def test_other_users_untouched(self):
        user, other = UserFactory(), UserFactory()
        wm = WorkspaceMemberFactory(member=other, role=15, is_active=False)

        reactivate_suspended_memberships(user)
        assert not WorkspaceMember.objects.get(id=wm.id).is_active

    def test_oauth_authenticate_reactivates(self):
        user = UserFactory()
        wm = WorkspaceMemberFactory(member=user, role=15, is_active=False)
        adapter = OauthAdapter.__new__(OauthAdapter)
        with mock.patch.object(OauthAdapter, "set_token_data"), mock.patch.object(OauthAdapter, "set_user_data"), \
                mock.patch.object(OauthAdapter, "complete_login_or_signup", return_value=user):
            assert adapter.authenticate() == user
        assert WorkspaceMember.objects.get(id=wm.id).is_active
