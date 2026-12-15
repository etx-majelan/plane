# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Session routes of the web: the development panel, branch creation, the project's GitHub settings"""

from django.core.cache import cache
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Issue, Project, State
from plane.majelan.github import client
from plane.majelan.github.automation import EVENTS, advance, effective_mapping
from plane.majelan.workspace_automations import GITHUB, IMPOSED, imposed
from plane.majelan.github.branch_names import branch_suffix, is_valid_branch_name
from plane.majelan.github.config import GithubConfig, get_config
from plane.majelan.github.handlers import is_link_only, link, upsert_repository
from plane.majelan.github.models import (
    GitBranch,
    GitProjectSettings,
    GitPullRequest,
    GitWorkItemLink,
    GitWorkItemStage,
)
from plane.majelan.state_lock import state_lock

REPOSITORIES_KEY = "majelan:github:repositories"


def config_for(slug: str) -> GithubConfig | None:
    """The configuration when the module is on and maps this workspace"""
    config = get_config()
    return config if config is not None and config.workspace_slug == slug else None


def not_found() -> Response:
    return Response({"error": "GitHub is not configured for this workspace"}, status=status.HTTP_404_NOT_FOUND)


def bad_request(error: str) -> Response:
    return Response({"error": error}, status=status.HTTP_400_BAD_REQUEST)


def installation_repositories(config: GithubConfig) -> list[dict]:
    repositories = cache.get(REPOSITORIES_KEY)
    if repositories is None:
        repositories = [
            {key: repo[key] for key in ("id", "full_name", "default_branch", "private")}
            for repo in client.paginate("/installation/repositories", config=config, item_key="repositories")
            if not repo["archived"]
        ]
        cache.set(REPOSITORIES_KEY, repositories, timeout=300)
    return repositories


def installation_repository(config: GithubConfig, github_id) -> dict | None:
    if type(github_id) is not int:
        return None
    return next((repo for repo in installation_repositories(config) if repo["id"] == github_id), None)


def store_repository(repo: dict):
    stored, _ = upsert_repository({**repo, "html_url": f"https://github.com/{repo['full_name']}", "archived": False})
    return stored


def _pull_request(pr: GitPullRequest, automation: bool) -> dict:
    approved = pr.state == GitPullRequest.State.OPEN and bool(pr.reviews)
    return {
        "id": str(pr.id),
        "repository": pr.repository.full_name,
        "number": pr.number,
        "title": pr.title,
        "html_url": pr.html_url,
        "state": pr.state,
        "approved": approved and all(review == "APPROVED" for review in pr.reviews.values()),
        "checks_conclusion": pr.checks_conclusion,
        "failing_required_checks": pr.failing_required_checks,
        "requested_reviewers": pr.requested_reviewers,
        "reviews": pr.reviews,
        "commits_count": pr.commits_count,
        "author_login": pr.author_login,
        "head_ref": pr.head_ref,
        "merged_at": pr.merged_at,
        "automation": automation,
    }


def development(issue: Issue) -> dict:
    links = GitWorkItemLink.objects.filter(issue=issue).select_related(
        "pull_request__repository", "branch__repository", "commit__repository"
    )
    pull_requests = [(link.pull_request, link.automation) for link in links if link.pull_request_id]
    branches = [(link.branch, link.automation) for link in links if link.branch_id and not link.branch.ref_deleted_at]
    # A branch with a pull request shows as the pull request.
    heads = set(
        GitPullRequest.objects.filter(
            repository_id__in={branch.repository_id for branch, _ in branches},
            head_ref__in={branch.name for branch, _ in branches},
        ).values_list("repository_id", "head_ref")
    )
    commits = [link.commit for link in links if link.commit_id]
    stages = GitWorkItemStage.objects.filter(issue=issue).select_related("deployment")
    return {
        "pull_requests": [_pull_request(pr, automation) for pr, automation in pull_requests],
        "branches": [
            {
                "id": str(branch.id),
                "repository": branch.repository.full_name,
                "name": branch.name,
                "html_url": branch.html_url,
                "automation": automation,
            }
            for branch, automation in branches
            if (branch.repository_id, branch.name) not in heads
        ],
        "commits": [
            {
                "id": str(commit.id),
                "repository": commit.repository.full_name,
                "sha": commit.sha,
                "message": commit.message,
                "html_url": commit.html_url,
                "author_login": commit.author_login,
                "committed_at": commit.committed_at,
            }
            for commit in commits
        ],
        # Source of the state lock (INFRA-123), or None
        "state_lock": state_lock(issue),
        "stages": [
            {
                "stage": stage.stage,
                "environment": stage.deployment.environment,
                "html_url": stage.deployment.html_url,
                "reached_at": stage.reached_at,
            }
            for stage in stages
        ],
    }


class DevelopmentEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id, issue_id):
        issue = Issue.objects.select_related("project").get(pk=issue_id, project_id=project_id, workspace__slug=slug)
        config = config_for(slug)
        data = {"configured": config is not None, "branch_suffix": branch_suffix(issue)}
        empty = {"pull_requests": [], "branches": [], "commits": [], "stages": []}
        return Response({**data, **(development(issue) if config else empty)})


class BranchEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def post(self, request, slug, project_id, issue_id):
        config = config_for(slug)
        if config is None:
            return not_found()
        issue = Issue.objects.get(pk=issue_id, project_id=project_id, workspace__slug=slug)
        name = request.data.get("name")
        if not isinstance(name, str) or not is_valid_branch_name(name):
            return bad_request("Invalid branch name")
        repo = installation_repository(config, request.data.get("repository_id"))
        if repo is None:
            return bad_request("Unknown repository")
        refs = f"/repos/{repo['full_name']}/git/ref"
        head = client.gh("GET", f"{refs}/heads/{repo['default_branch']}", config=config).json()["object"]["sha"]
        try:
            client.gh("POST", f"{refs}s", config=config, json={"ref": f"refs/heads/{name}", "sha": head})
        except client.GithubError as e:
            if e.status == 422 and "already exists" in str(e.body):
                return Response({"error": "The branch already exists"}, status=status.HTTP_409_CONFLICT)
            raise
        stored = store_repository(repo)
        branch, _ = GitBranch.objects.update_or_create(
            repository=stored,
            name=name,
            defaults={"html_url": f"{stored.html_url}/tree/{name}", "ref_deleted_at": None},
        )
        automation = not is_link_only(config, stored)
        link([issue.id], automation=automation, branch=branch)
        if automation:
            advance([issue.id], "opened")
        return Response({"name": name, "html_url": branch.html_url}, status=status.HTTP_201_CREATED)


class RepositoriesEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        config = config_for(slug)
        return not_found() if config is None else Response(installation_repositories(config))


def validate_state_mapping(project: Project, mapping, keys, label: str) -> str | None:
    """Why a state_mapping cannot be stored, or None"""
    if (
        not isinstance(mapping, dict)
        or not set(mapping) <= set(keys)
        or not all(value is None or isinstance(value, str) for value in mapping.values())
    ):
        return f"state_mapping maps {label} to state ids or null"
    state_ids = {value for value in mapping.values() if value is not None}
    # An invalid id raises a ValidationError, which the base view answers with 400.
    if State.objects.filter(project=project, id__in=state_ids).count() != len(state_ids):
        return "A state does not belong to the project"
    return None


def project_settings(project: Project) -> dict:
    stored = GitProjectSettings.objects.filter(project=project).first()
    return {
        "repository_ids": sorted(stored.repositories.values_list("github_id", flat=True)) if stored else [],
        "state_mapping": effective_mapping(project),
        "state_mapping_imposed": imposed(project.workspace_id, GITHUB),
    }


class ProjectSettingsEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id):
        if config_for(slug) is None:
            return not_found()
        return Response(project_settings(Project.objects.get(pk=project_id, workspace__slug=slug)))

    @allow_permission([ROLE.ADMIN])
    def patch(self, request, slug, project_id):
        config = config_for(slug)
        if config is None:
            return not_found()
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        data = request.data if isinstance(request.data, dict) else {}
        mapping, repository_ids = data.get("state_mapping"), data.get("repository_ids")
        if mapping is not None and imposed(project.workspace_id, GITHUB):
            return bad_request(IMPOSED)
        if mapping is not None:
            error = validate_state_mapping(project, mapping, EVENTS, "automation events")
            if error:
                return bad_request(error)
        if repository_ids is not None:
            if not isinstance(repository_ids, list):
                return bad_request("repository_ids is a list of GitHub repository ids")
            repos = [installation_repository(config, github_id) for github_id in repository_ids]
            if None in repos:
                return bad_request("Unknown repository")
        stored, _ = GitProjectSettings.objects.get_or_create(project=project)
        if mapping is not None:
            stored.state_mapping = mapping
            stored.save(update_fields=["state_mapping", "updated_at"])
        if repository_ids is not None:
            stored.repositories.set([store_repository(repo) for repo in repos])
        return Response(project_settings(project))
