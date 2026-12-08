# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from plane.db.models import Issue
from plane.majelan.github.models import (
    GitBranch,
    GitDeployment,
    GitPullRequest,
    GitRepository,
    GitWorkItemLink,
    GitWorkItemStage,
)


@pytest.fixture
def issue(project, states):
    return Issue.objects.create(name="W", workspace=project.workspace, project=project, state=states["backlog"])


@pytest.fixture
def repository(db):
    return GitRepository.objects.create(
        github_id=1, full_name="example-org/app", default_branch="main", html_url="https://github.com/example-org/app"
    )


@pytest.fixture
def branch(repository):
    return GitBranch.objects.create(repository=repository, name="feat/MJP-1-x", html_url="https://example.invalid/b")


@pytest.fixture
def pull_request(repository):
    return GitPullRequest.objects.create(
        repository=repository,
        number=1,
        title="MJP-1",
        html_url="https://example.invalid/p",
        state="open",
        github_updated_at=timezone.now(),
    )


@pytest.mark.django_db
def test_link_needs_exactly_one_target(issue, branch, pull_request):
    with pytest.raises(IntegrityError), transaction.atomic():
        GitWorkItemLink.objects.create(issue=issue, automation=True)
    with pytest.raises(IntegrityError), transaction.atomic():
        GitWorkItemLink.objects.create(issue=issue, branch=branch, pull_request=pull_request, automation=True)
    GitWorkItemLink.objects.create(issue=issue, branch=branch, automation=True)


@pytest.mark.django_db
def test_link_unique_per_target(issue, branch, pull_request):
    GitWorkItemLink.objects.create(issue=issue, branch=branch, automation=True)
    GitWorkItemLink.objects.create(issue=issue, pull_request=pull_request, automation=False)
    with pytest.raises(IntegrityError), transaction.atomic():
        GitWorkItemLink.objects.create(issue=issue, branch=branch, automation=False)


@pytest.mark.django_db
def test_stage_unique_per_issue_and_stage(issue, repository):
    deployment = GitDeployment.objects.create(
        repository=repository,
        github_id=1,
        environment="production",
        stage="production",
        sha="a" * 40,
        ref="main",
        html_url="https://example.invalid/d",
        deployed_at=timezone.now(),
    )
    GitWorkItemStage.objects.create(issue=issue, stage="production", deployment=deployment, reached_at=timezone.now())
    GitWorkItemStage.objects.create(issue=issue, stage="staging", deployment=deployment, reached_at=timezone.now())
    with pytest.raises(IntegrityError), transaction.atomic():
        GitWorkItemStage.objects.create(
            issue=issue, stage="production", deployment=deployment, reached_at=timezone.now()
        )
