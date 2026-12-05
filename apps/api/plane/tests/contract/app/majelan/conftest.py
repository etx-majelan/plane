# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import Issue
from plane.majelan.epic_type import ensure_epic_type
from plane.tests.contract.api.majelan.conftest import celery_eager, other_project, project, states  # noqa: F401


def make_issue(project, state, name="W", **kwargs):  # noqa: F811
    return Issue.objects.create(name=name, workspace=project.workspace, project=project, state=state, **kwargs)


@pytest.fixture
def epic(project, states, create_user):  # noqa: F811
    return make_issue(project, states["started"], name="E", type=ensure_epic_type(project), created_by=create_user)


@pytest.fixture
def plain(project, states, create_user):  # noqa: F811
    return make_issue(project, states["backlog"], name="P", created_by=create_user)
