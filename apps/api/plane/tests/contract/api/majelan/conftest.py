# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.celery import app as celery_app
from plane.db.models import (
    DEFAULT_STATES,
    Project,
    ProjectMember,
    State,
    StateGroup,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.db.models.api import APIToken


@pytest.fixture
def project(db, workspace, create_user):
    """A project of the workspace, with create_user as admin member"""
    project = Project.objects.create(
        name="Majelan Project", identifier="MJP", workspace=workspace, created_by=create_user
    )
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture
def states(project):
    """One state per group of the project, keyed by group"""
    return {
        s["group"]: State.objects.create(project=project, workspace=project.workspace, **s)
        for s in DEFAULT_STATES
        if s["group"] != StateGroup.TRIAGE.value and s["name"] != "Discovery"
    }


@pytest.fixture
def other_project(db, workspace, create_user):
    """A private project of the same workspace that create_user is not a member of"""
    return Project.objects.create(
        name="Other Project", identifier="OTH", workspace=workspace, created_by=create_user, network=0
    )


@pytest.fixture
def foreign_project(db, create_user):
    """A project of another workspace, with create_user as admin member"""
    workspace = Workspace.objects.create(name="Foreign Workspace", owner=create_user, slug="foreign-workspace")
    WorkspaceMember.objects.create(workspace=workspace, member=create_user, role=20)
    project = Project.objects.create(name="Foreign", identifier="FRN", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture
def member_client(project):
    """An API client for a workspace and project member (role 15)"""
    member = User.objects.create(email="member@plane.so", username="member", first_name="M", last_name="M")
    WorkspaceMember.objects.create(workspace=project.workspace, member=member, role=15)
    ProjectMember.objects.create(project=project, member=member, role=15, is_active=True)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=member, label="m", token="member-token").token)
    return client


@pytest.fixture
def guest_client(project):
    """An API client for a workspace and project guest (role 5)"""
    guest = User.objects.create(email="guest@plane.so", username="guest", first_name="G", last_name="G")
    WorkspaceMember.objects.create(workspace=project.workspace, member=guest, role=5)
    ProjectMember.objects.create(project=project, member=guest, role=5, is_active=True)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=guest, label="g", token="guest-token").token)
    return client


@pytest.fixture
def celery_eager():
    """Run the activity tasks in-process, so the history rows exist"""
    always_eager, propagates = celery_app.conf.task_always_eager, celery_app.conf.task_eager_propagates
    celery_app.conf.task_always_eager, celery_app.conf.task_eager_propagates = True, False
    yield
    celery_app.conf.task_always_eager, celery_app.conf.task_eager_propagates = always_eager, propagates
