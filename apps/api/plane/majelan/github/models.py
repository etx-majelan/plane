# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import models
from django.db.models import Q

from plane.db.models.base import BaseModel


class GithubDelivery(BaseModel):
    """A webhook delivery, keyed by its X-GitHub-Delivery GUID; created_at is the reception time"""

    guid = models.CharField(max_length=64, unique=True)
    event = models.CharField(max_length=64)
    action = models.CharField(max_length=64, default="")
    payload = models.JSONField()
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(default="")

    class Meta:
        db_table = "majelan_github_deliveries"


class GitRepository(BaseModel):
    github_id = models.BigIntegerField(unique=True)
    full_name = models.CharField(max_length=255)
    default_branch = models.CharField(max_length=255)
    html_url = models.CharField(max_length=500)
    archived = models.BooleanField(default=False)
    private = models.BooleanField(default=True)
    last_production_deployed_at = models.DateTimeField(null=True, blank=True)
    deployments_seeded = models.BooleanField(default=False)

    class Meta:
        db_table = "majelan_github_repositories"


class GitBranch(BaseModel):
    repository = models.ForeignKey(GitRepository, related_name="branches", on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    html_url = models.CharField(max_length=500)
    # deleted_at is the soft-delete field
    ref_deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "majelan_github_branches"
        constraints = [
            models.UniqueConstraint(fields=["repository", "name"], name="majelan_github_branch_unique_name"),
        ]


class GitPullRequest(BaseModel):
    class State(models.TextChoices):
        DRAFT = "draft"
        OPEN = "open"
        MERGED = "merged"
        CLOSED = "closed"

    class Checks(models.TextChoices):
        SUCCESS = "success"
        FAILURE = "failure"
        PENDING = "pending"

    repository = models.ForeignKey(GitRepository, related_name="pull_requests", on_delete=models.CASCADE)
    number = models.IntegerField()
    title = models.CharField(max_length=512)
    html_url = models.CharField(max_length=500)
    state = models.CharField(max_length=16, choices=State.choices)
    author_login = models.CharField(max_length=255, default="")
    head_ref = models.CharField(max_length=255, default="")
    head_sha = models.CharField(max_length=40, default="")
    merge_commit_sha = models.CharField(max_length=40, null=True, blank=True)
    merged_at = models.DateTimeField(null=True, blank=True)
    requested_reviewers = models.JSONField(default=list)
    # login -> latest review state
    reviews = models.JSONField(default=dict)
    checks_conclusion = models.CharField(max_length=16, choices=Checks.choices, null=True, blank=True)
    # Names of the head commit's failing checks that the base branch requires
    failing_required_checks = models.JSONField(default=list)
    commits_count = models.IntegerField(default=0)
    github_updated_at = models.DateTimeField()
    bot_comment_id = models.BigIntegerField(null=True, blank=True)

    class Meta:
        db_table = "majelan_github_pull_requests"
        constraints = [
            models.UniqueConstraint(fields=["repository", "number"], name="majelan_github_pull_request_unique_number"),
        ]


class GitCommit(BaseModel):
    repository = models.ForeignKey(GitRepository, related_name="commits", on_delete=models.CASCADE)
    sha = models.CharField(max_length=40)
    message = models.CharField(max_length=1024)
    author_login = models.CharField(max_length=255, default="")
    html_url = models.CharField(max_length=500)
    committed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "majelan_github_commits"
        constraints = [
            models.UniqueConstraint(fields=["repository", "sha"], name="majelan_github_commit_unique_sha"),
        ]


class GitWorkItemLink(BaseModel):
    """A work item linked to exactly one branch, pull request or commit; automation links can move it"""

    issue = models.ForeignKey("db.Issue", related_name="majelan_git_links", on_delete=models.CASCADE)
    branch = models.ForeignKey(GitBranch, related_name="links", on_delete=models.CASCADE, null=True, blank=True)
    pull_request = models.ForeignKey(
        GitPullRequest, related_name="links", on_delete=models.CASCADE, null=True, blank=True
    )
    commit = models.ForeignKey(GitCommit, related_name="links", on_delete=models.CASCADE, null=True, blank=True)
    automation = models.BooleanField(default=False)

    class Meta:
        db_table = "majelan_github_work_item_links"
        constraints = [
            models.CheckConstraint(
                condition=Q(branch__isnull=False, pull_request__isnull=True, commit__isnull=True)
                | Q(branch__isnull=True, pull_request__isnull=False, commit__isnull=True)
                | Q(branch__isnull=True, pull_request__isnull=True, commit__isnull=False),
                name="majelan_github_link_exactly_one_target",
            ),
            models.UniqueConstraint(
                fields=["issue", "branch"], condition=Q(branch__isnull=False), name="majelan_github_link_unique_branch"
            ),
            models.UniqueConstraint(
                fields=["issue", "pull_request"],
                condition=Q(pull_request__isnull=False),
                name="majelan_github_link_unique_pull_request",
            ),
            models.UniqueConstraint(
                fields=["issue", "commit"], condition=Q(commit__isnull=False), name="majelan_github_link_unique_commit"
            ),
        ]


class GitDeployment(BaseModel):
    class Stage(models.TextChoices):
        STAGING = "staging"
        PRODUCTION = "production"

    repository = models.ForeignKey(GitRepository, related_name="deployments", on_delete=models.CASCADE)
    github_id = models.BigIntegerField(unique=True)
    environment = models.CharField(max_length=255)
    stage = models.CharField(max_length=16, choices=Stage.choices)
    sha = models.CharField(max_length=40)
    ref = models.CharField(max_length=255)
    html_url = models.CharField(max_length=500)
    deployed_at = models.DateTimeField()

    class Meta:
        db_table = "majelan_github_deployments"


class GitWorkItemStage(BaseModel):
    """The first time a work item reached a stage"""

    issue = models.ForeignKey("db.Issue", related_name="majelan_git_stages", on_delete=models.CASCADE)
    stage = models.CharField(max_length=16, choices=GitDeployment.Stage.choices)
    deployment = models.ForeignKey(GitDeployment, related_name="stages", on_delete=models.CASCADE)
    reached_at = models.DateTimeField()

    class Meta:
        db_table = "majelan_github_work_item_stages"
        constraints = [
            models.UniqueConstraint(fields=["issue", "stage"], name="majelan_github_stage_unique_issue_stage"),
        ]


class GitProjectSettings(BaseModel):
    project = models.OneToOneField("db.Project", related_name="majelan_github_settings", on_delete=models.CASCADE)
    repositories = models.ManyToManyField(GitRepository, blank=True, related_name="project_settings")
    # automation event -> state id, or None for no change
    state_mapping = models.JSONField(default=dict)

    class Meta:
        db_table = "majelan_github_project_settings"
