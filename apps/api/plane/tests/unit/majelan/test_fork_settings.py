# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.db import IntegrityError, transaction

from plane.db.models import Issue, State
from plane.majelan.fork_settings import get_setting, set_setting
from plane.majelan.models import ForkSetting
from plane.tests.factories import ProjectFactory, WorkspaceFactory


@pytest.fixture
def scopes(db):
    project = ProjectFactory()
    state = State.objects.create(name="Todo", project=project, workspace=project.workspace, group="unstarted")
    issue = Issue.objects.create(name="W", workspace=project.workspace, project=project, state=state)
    return project.workspace, project, issue


@pytest.mark.unit
@pytest.mark.django_db
class TestForkSettings:
    def test_get_returns_default_when_unset(self, scopes):
        workspace, project, issue = scopes

        assert get_setting(workspace, "toggle") is None
        assert get_setting(project, "toggle", False) is False
        assert get_setting(issue, "toggle", {"a": 1}) == {"a": 1}

    def test_set_then_get(self, scopes):
        _, project, _ = scopes

        set_setting(project, "toggle", {"enabled": True, "n": 3})

        assert get_setting(project, "toggle") == {"enabled": True, "n": 3}

    def test_set_overwrites_in_place(self, scopes):
        workspace, _, _ = scopes
        set_setting(workspace, "toggle", True)

        set_setting(workspace, "toggle", False)

        assert get_setting(workspace, "toggle", True) is False
        assert ForkSetting.objects.filter(workspace=workspace, key="toggle").count() == 1

    def test_scopes_and_keys_are_isolated(self, scopes):
        workspace, project, issue = scopes
        other_project = ProjectFactory(workspace=workspace, name="Other", identifier="OTH")
        set_setting(workspace, "toggle", "workspace")
        set_setting(project, "toggle", "project")
        set_setting(issue, "toggle", "issue")

        assert get_setting(workspace, "toggle") == "workspace"
        assert get_setting(project, "toggle") == "project"
        assert get_setting(issue, "toggle") == "issue"
        assert get_setting(other_project, "toggle") is None
        assert get_setting(project, "other") is None
        assert get_setting(WorkspaceFactory(), "toggle") is None

    def test_set_after_soft_delete(self, scopes):
        _, project, _ = scopes
        set_setting(project, "toggle", 1).delete()

        assert get_setting(project, "toggle") is None
        set_setting(project, "toggle", 2)
        assert get_setting(project, "toggle") == 2

    @pytest.mark.parametrize("scope_index", [0, 1, 2])
    def test_one_row_per_scope_and_key(self, scopes, scope_index):
        workspace, project, issue = scopes
        fields = [
            {"workspace": workspace},
            {"workspace": workspace, "project": project},
            {"workspace": workspace, "issue": issue},
        ][scope_index]
        ForkSetting.objects.create(key="toggle", value=1, **fields)

        with pytest.raises(IntegrityError), transaction.atomic():
            ForkSetting.objects.create(key="toggle", value=2, **fields)

    def test_project_and_issue_together_rejected(self, scopes):
        workspace, project, issue = scopes

        with pytest.raises(IntegrityError), transaction.atomic():
            ForkSetting.objects.create(workspace=workspace, project=project, issue=issue, key="toggle", value=1)

    def test_rows_go_with_their_scope(self, scopes):
        _, project, issue = scopes
        set_setting(issue, "toggle", True)
        set_setting(project, "toggle", True)

        project.delete(soft=False)

        assert not ForkSetting.all_objects.filter(key="toggle").exclude(project=None, issue=None).exists()

    def test_unknown_scope_rejected(self):
        with pytest.raises(TypeError):
            get_setting(object(), "toggle")
