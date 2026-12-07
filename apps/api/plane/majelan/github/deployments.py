# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Successful staging and production deployments: what they shipped, and the work items it reached"""

from datetime import datetime, timedelta

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from plane.majelan.github import client
from plane.majelan.github.config import GithubConfig, stage_for_environment
from plane.majelan.github.handlers import _advance, _resolve_ids, automation_issue_ids, handles, upsert_repository
from plane.majelan.github.models import (
    GitDeployment,
    GitPullRequest,
    GitRepository,
    GitWorkItemLink,
    GitWorkItemStage,
)

PRODUCTION = GitDeployment.Stage.PRODUCTION


def counts(config: GithubConfig, repo: GitRepository, ref: str) -> bool:
    """Only the default branch and tags ship: pull request jobs also use deployment environments"""
    if ref == repo.default_branch:
        return True
    try:
        client.gh("GET", f"/repos/{repo.full_name}/git/ref/tags/{ref}", config=config)
    except client.GithubError as e:
        if e.status == 404:
            return False
        raise
    return True


def shipped_commits(config: GithubConfig, repo: GitRepository, base: str, head: str) -> list[dict] | None:
    """The commits head adds to base; None for a rollback or a redeploy"""
    url, params, commits = f"/repos/{repo.full_name}/compare/{base}...{head}", {"per_page": 100}, []
    while url:
        response = client.gh("GET", url, config=config, params=params)
        data = response.json()
        if data["status"] in ("behind", "identical"):
            return None
        commits += data["commits"]
        url, params = response.links.get("next", {}).get("url"), None
    return commits


@handles("deployment_status")
def on_deployment_status(config: GithubConfig, payload: dict):
    status, deployment = payload["deployment_status"], payload["deployment"]
    stage = stage_for_environment(config, deployment["environment"])
    if status["state"] != "success" or stage is None:
        return
    repo, _ = upsert_repository(payload["repository"])
    if GitDeployment.objects.filter(github_id=deployment["id"]).exists() or not counts(config, repo, deployment["ref"]):
        return
    deployed_at = parse_datetime(status["created_at"])
    # Redelivered events arrive out of order: the base is the deployment before this one in time.
    previous = (
        GitDeployment.objects.filter(repository=repo, stage=stage, deployed_at__lt=deployed_at)
        .order_by("-deployed_at")
        .first()
    )
    stored, created = GitDeployment.objects.get_or_create(
        github_id=deployment["id"],
        defaults={
            "repository": repo,
            "environment": deployment["environment"],
            "stage": stage,
            "sha": deployment["sha"],
            "ref": deployment["ref"],
            "html_url": status.get("log_url") or status.get("target_url") or "",
            "deployed_at": deployed_at,
        },
    )
    if not created:
        return
    if stage == PRODUCTION:
        repo.last_production_deployed_at = max(repo.last_production_deployed_at or deployed_at, deployed_at)
        repo.save(update_fields=["last_production_deployed_at", "updated_at"])
    commits = shipped_commits(config, repo, previous.sha, stored.sha) if previous else None
    if not commits:
        return
    pull_requests = list(
        GitPullRequest.objects.filter(repository=repo, merge_commit_sha__in=[c["sha"] for c in commits])
    )
    reached = set(_resolve_ids(config, *(c["commit"]["message"] for c in commits)))
    reached |= set(GitWorkItemLink.objects.filter(pull_request__in=pull_requests).values_list("issue_id", flat=True))
    for issue_id in reached:
        GitWorkItemStage.all_objects.get_or_create(
            issue_id=issue_id, stage=stage, defaults={"deployment": stored, "reached_at": deployed_at}
        )
    _advance(set().union(*(automation_issue_ids(pr) for pr in pull_requests)), stage)


def recent_production(config: GithubConfig, repo: GitRepository) -> datetime | None:
    """The newest production deployment of the last 90 days whose ref counts"""
    since = timezone.now() - timedelta(days=90)
    for deployment in client.paginate(f"/repos/{repo.full_name}/deployments", config=config):  # newest first
        created_at = parse_datetime(deployment["created_at"])
        if created_at < since:
            return None
        if stage_for_environment(config, deployment["environment"]) == PRODUCTION and counts(
            config, repo, deployment["ref"]
        ):
            return created_at
    return None
