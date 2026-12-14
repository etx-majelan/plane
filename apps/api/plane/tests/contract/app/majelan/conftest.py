# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import Issue, IssueLabel, Label
from plane.majelan.epic_type import ensure_epic_type
from plane.tests.contract.api.majelan.conftest import celery_eager, other_project, project, states  # noqa: F401


def make_issue(project, state, name="W", **kwargs):  # noqa: F811
    issue = Issue.objects.create(name=name, workspace=project.workspace, project=project, state=state, **kwargs)
    # A work item needs a label to be updated (INFRA-117)
    label, _ = Label.objects.get_or_create(project=project, workspace=project.workspace, name="Fixture")
    IssueLabel.objects.create(issue=issue, label=label, project=project, workspace=project.workspace)
    return issue


@pytest.fixture
def epic(project, states, create_user):  # noqa: F811
    return make_issue(project, states["started"], name="E", type=ensure_epic_type(project), created_by=create_user)


@pytest.fixture
def plain(project, states, create_user):  # noqa: F811
    return make_issue(project, states["backlog"], name="P", created_by=create_user)
