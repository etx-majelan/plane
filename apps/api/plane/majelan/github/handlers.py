# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""One handler per GitHub event: store branches, pull requests and commits, link them, move work items"""

from collections.abc import Callable, Iterable
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from plane.majelan.github import client
from plane.majelan.github.automation import advance
from plane.majelan.github.config import GithubConfig
from plane.majelan.github.keys import find_keys, resolve_keys
from plane.majelan.github.models import GitBranch, GitCommit, GitPullRequest, GitRepository, GitWorkItemLink
from plane.majelan.state_lock import lock_state
from plane.utils.exception_logger import log_exception

# GitHub event -> handler(config, payload)
HANDLERS: dict[str, Callable[[GithubConfig, dict], None]] = {}

REVIEW_STATES = ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")
FAILED_RUN_CONCLUSIONS = ("FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE")
FAILED_STATUS_STATES = ("FAILURE", "ERROR")
# From ready for review onwards, a state the connector sets can no longer be changed by hand (INFRA-123).
LOCKING_EVENTS = ("review_requested", "changes_requested", "approved", "merged", "staging", "production")
# isRequired answers for the base branch's branch protection and rulesets alike.
# shortcut: reads the first 100 checks only; paginate if a repository ever runs more.
CHECKS_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      commits(last: 1) { nodes { commit { statusCheckRollup { state contexts(first: 100) { nodes {
        __typename
        ... on CheckRun { name status conclusion isRequired(pullRequestNumber: $number) }
        ... on StatusContext { context state isRequired(pullRequestNumber: $number) }
      } } } } } }
    }
  }
}
"""


def handles(event):
    def register(handler):
        HANDLERS[event] = handler
        return handler

    return register


def upsert_repository(payload_repo: dict) -> tuple[GitRepository, bool]:
    repo, created = GitRepository.objects.update_or_create(
        github_id=payload_repo["id"],
        defaults={
            "full_name": payload_repo["full_name"],
            "default_branch": payload_repo.get("default_branch") or "",
            "html_url": payload_repo["html_url"],
            "archived": bool(payload_repo.get("archived")),
            "private": bool(payload_repo.get("private")),
        },
    )
    if created:
        from plane.majelan.github.tasks import seed_repository_deployments  # tasks imports this module

        transaction.on_commit(lambda: seed_repository_deployments.delay(str(repo.id)))
    return repo, created


def is_link_only(config: GithubConfig, repo: GitRepository) -> bool:
    return repo.full_name.lower() in config.link_only_repositories


def link(issue_ids: Iterable, *, automation: bool, branch=None, pull_request=None, commit=None) -> list:
    """Create or update the links of one target; returns the issue ids newly linked"""
    created_ids = []
    for issue_id in issue_ids:
        _, created = GitWorkItemLink.all_objects.update_or_create(
            issue_id=issue_id,
            branch=branch,
            pull_request=pull_request,
            commit=commit,
            defaults={"automation": automation, "deleted_at": None},
        )
        if created:
            created_ids.append(issue_id)
    return created_ids


def _resolve_ids(config, *texts) -> list:
    return [issue.id for issue in resolve_keys(config.workspace_slug, find_keys(*texts)).values()]


def _pull_request_state(pr: dict) -> str:
    if pr.get("merged") or pr.get("merged_at"):
        return GitPullRequest.State.MERGED
    if pr["state"] == "closed":
        return GitPullRequest.State.CLOSED
    return GitPullRequest.State.DRAFT if pr.get("draft") else GitPullRequest.State.OPEN


def _is_current(pull_request: GitPullRequest, payload: dict) -> bool:
    return parse_datetime(payload["pull_request"]["updated_at"]) >= pull_request.github_updated_at


def sync_pull_request(config: GithubConfig, payload: dict) -> GitPullRequest | None:
    """Store the payload's snapshot unless an older one, and recompute its links; None for a fork"""
    pr = payload["pull_request"]
    head_repo = pr["head"].get("repo")
    # Anyone can open a pull request from a fork of a public repository: it moves nothing.
    if not head_repo or head_repo["id"] != pr["base"]["repo"]["id"]:
        return None
    repo, _ = upsert_repository(payload["repository"])
    merged = _pull_request_state(pr) == GitPullRequest.State.MERGED
    fields = {
        "title": pr["title"][:512],
        "html_url": pr["html_url"],
        "state": _pull_request_state(pr),
        "author_login": (pr.get("user") or {}).get("login", ""),
        "head_ref": pr["head"]["ref"],
        "head_sha": pr["head"]["sha"],
        # An open pull request's merge_commit_sha is a test merge that never ships.
        "merge_commit_sha": pr.get("merge_commit_sha") if merged else None,
        "merged_at": parse_datetime(pr["merged_at"]) if pr.get("merged_at") else None,
        "requested_reviewers": [reviewer["login"] for reviewer in pr.get("requested_reviewers") or []],
        "github_updated_at": parse_datetime(pr["updated_at"]),
    }
    if "commits" in pr:
        fields["commits_count"] = pr["commits"]
    stored, created = GitPullRequest.objects.get_or_create(repository=repo, number=pr["number"], defaults=fields)
    old_title = stored.title
    if not created:
        # Redelivered events arrive out of order: an older snapshot must not overwrite a newer one.
        stored = GitPullRequest.objects.select_for_update().get(pk=stored.pk)
        if not _is_current(stored, payload):
            return stored
        if stored.head_sha != fields["head_sha"]:
            stored.checks_conclusion = None
            stored.failing_required_checks = []
        for name, value in fields.items():
            setattr(stored, name, value)
        stored.save()

    automation_keys, body_keys = find_keys(pr["head"]["ref"], pr["title"]), find_keys(pr.get("body"))
    resolved = resolve_keys(config.workspace_slug, automation_keys + body_keys)
    wanted = {resolved[key].id: False for key in body_keys if key in resolved}
    wanted.update({resolved[key].id: not is_link_only(config, repo) for key in automation_keys if key in resolved})
    current = GitWorkItemLink.all_objects.filter(pull_request=stored)
    before = set(current.values_list("issue_id", "automation"))
    current.exclude(issue_id__in=wanted).delete()
    for automation in (True, False):
        link([i for i, auto in wanted.items() if auto is automation], automation=automation, pull_request=stored)
    if before != set(wanted.items()) or (wanted and old_title != stored.title):
        from plane.majelan.github.tasks import sync_bot_comment  # tasks imports this module

        transaction.on_commit(lambda: sync_bot_comment.delay(str(stored.id)))
    return stored


def automation_issue_ids(pull_request: GitPullRequest) -> set:
    """Work items an event of the pull request moves: its automation links and its head branch's"""
    return set(
        GitWorkItemLink.objects.filter(
            Q(pull_request=pull_request)
            | Q(branch__repository_id=pull_request.repository_id, branch__name=pull_request.head_ref),
            automation=True,
        ).values_list("issue_id", flat=True)
    )


def has_recent_production(repo: GitRepository) -> bool:
    return bool(repo.last_production_deployed_at) and repo.last_production_deployed_at >= timezone.now() - timedelta(
        days=90
    )


def merge_events(repo: GitRepository) -> tuple[str, ...]:
    """Repositories that do not deploy through GitHub complete their work items at merge"""
    if not repo.deployments_seeded:
        from plane.majelan.github.tasks import seed_repository_deployments  # tasks imports this module

        try:
            seed_repository_deployments(str(repo.id))
        except client.GithubError as e:
            # Unknown whether it deploys: completing cannot be undone, so wait for a later merge to seed it.
            log_exception(e)
            return ("merged",)
        repo.refresh_from_db()
    return ("merged",) if has_recent_production(repo) else ("merged", "production")


def _advance(issue_ids, *events):
    issue_ids = list(issue_ids)
    if issue_ids:
        for event in events:
            moved = advance(issue_ids, event)
            if event in LOCKING_EVENTS:
                lock_state(moved, "github")


@handles("pull_request")
def on_pull_request(config: GithubConfig, payload: dict):
    pr = payload["pull_request"]
    linked = GitWorkItemLink.objects.filter(
        pull_request__repository__github_id=payload["repository"]["id"],
        pull_request__number=pr["number"],
        automation=True,
    )
    before = set(linked.values_list("issue_id", flat=True))
    stored = sync_pull_request(config, payload)
    if stored is None or not _is_current(stored, payload):
        return
    action, issue_ids = payload["action"], automation_issue_ids(stored)
    if action in ("opened", "reopened"):
        _advance(issue_ids, "opened")
    elif stored.state in (GitPullRequest.State.OPEN, GitPullRequest.State.DRAFT):
        # A key added to an open pull request (an edited title) counts as opening it for that work item.
        _advance(set(linked.values_list("issue_id", flat=True)) - before, "opened")
    if action in ("review_requested", "ready_for_review"):
        _advance(issue_ids, "review_requested")
    elif action == "closed" and stored.state == GitPullRequest.State.MERGED:
        _advance(issue_ids, *merge_events(stored.repository))


@handles("pull_request_review")
def on_pull_request_review(config: GithubConfig, payload: dict):
    stored = sync_pull_request(config, payload)
    if stored is None:
        return
    review = payload["review"]
    state = (review.get("state") or "").upper()
    if state in REVIEW_STATES:
        stored.reviews = {**stored.reviews, review["user"]["login"]: state}
        stored.save(update_fields=["reviews", "updated_at"])
    # GitHub ignores dismissed reviews; an edited one must not move the work item again.
    counted = [value for value in stored.reviews.values() if value != "DISMISSED"]
    if state == "CHANGES_REQUESTED" and payload.get("action") == "submitted":
        _advance(automation_issue_ids(stored), "changes_requested")
    elif counted and all(value == "APPROVED" for value in counted):
        _advance(automation_issue_ids(stored), "approved")


def _store_branch(config, repo, name) -> list:
    """Store a branch whose name carries a key, with its automation links; returns the issue ids linked"""
    issue_ids = _resolve_ids(config, name)
    if not issue_ids:
        return []
    branch, _ = GitBranch.objects.update_or_create(
        repository=repo, name=name, defaults={"html_url": f"{repo.html_url}/tree/{name}", "ref_deleted_at": None}
    )
    link(issue_ids, automation=not is_link_only(config, repo), branch=branch)
    return issue_ids if not is_link_only(config, repo) else []


@handles("create")
def on_create(config: GithubConfig, payload: dict):
    if payload.get("ref_type") != "branch":
        return
    repo, _ = upsert_repository(payload["repository"])
    _advance(_store_branch(config, repo, payload["ref"]), "opened")


@handles("delete")
def on_delete(config: GithubConfig, payload: dict):
    if payload.get("ref_type") != "branch":
        return
    GitBranch.objects.filter(repository__github_id=payload["repository"]["id"], name=payload["ref"]).update(
        ref_deleted_at=timezone.now()
    )


@handles("push")
def on_push(config: GithubConfig, payload: dict):
    if not payload["ref"].startswith("refs/heads/") or payload.get("deleted"):
        return
    repo, _ = upsert_repository(payload["repository"])
    name = payload["ref"].removeprefix("refs/heads/")
    if not GitBranch.objects.filter(repository=repo, name=name).exists():
        _store_branch(config, repo, name)
    for commit in payload.get("commits") or []:
        issue_ids = _resolve_ids(config, commit["message"])
        if not issue_ids:
            continue
        stored, _ = GitCommit.objects.get_or_create(
            repository=repo,
            sha=commit["id"],
            defaults={
                "message": commit["message"].split("\n", 1)[0][:1024],
                "author_login": (commit.get("author") or {}).get("username") or "",
                "html_url": commit["url"],
                "committed_at": parse_datetime(commit["timestamp"]) if commit.get("timestamp") else None,
            },
        )
        link(issue_ids, automation=False, commit=stored)


def pull_request_checks(contexts: list[dict]) -> tuple[str, list[str]]:
    """The checks conclusion and the failing required check names; a failing optional check counts as done"""
    failing, pending = set(), False
    for context in contexts:
        if context["__typename"] == "CheckRun":
            name, done = context["name"], context["status"] == "COMPLETED"
            failed = context.get("conclusion") in FAILED_RUN_CONCLUSIONS
        else:
            name, done = context["context"], context["state"] not in ("PENDING", "EXPECTED")
            failed = context["state"] in FAILED_STATUS_STATES
        pending = pending or not done
        if failed and context["isRequired"]:
            failing.add(name)
    if failing:
        return GitPullRequest.Checks.FAILURE, sorted(failing)
    return (GitPullRequest.Checks.PENDING if pending else GitPullRequest.Checks.SUCCESS), []


@handles("check_suite")
def on_check_suite(config: GithubConfig, payload: dict):
    if payload.get("action") not in ("requested", "rerequested", "completed"):
        return
    sha = payload["check_suite"]["head_sha"]
    pull_requests = GitPullRequest.objects.filter(
        repository__github_id=payload["repository"]["id"], head_sha=sha
    ).select_related("repository")
    for pull_request in pull_requests:
        owner, name = pull_request.repository.full_name.split("/", 1)
        variables = {"owner": owner, "name": name, "number": pull_request.number}
        data = client.gh("POST", "/graphql", config=config, json={"query": CHECKS_QUERY, "variables": variables}).json()
        errors = data.get("errors") or []
        # Without Commit statuses (read), GitHub nulls each commit status and answers the rest.
        if any(e.get("type") != "FORBIDDEN" or e.get("path", [])[-3:-1] != ["contexts", "nodes"] for e in errors):
            raise client.GithubError(200, errors)
        commits = data["data"]["repository"]["pullRequest"]["commits"]["nodes"]
        rollup = commits[0]["commit"]["statusCheckRollup"] if commits else None
        contexts = rollup["contexts"]["nodes"] if rollup else []
        conclusion, failing = pull_request_checks([context for context in contexts if context])
        if errors and conclusion == GitPullRequest.Checks.SUCCESS and rollup["state"] != "SUCCESS":
            conclusion = None  # the unreadable status may be a required one that fails
        # The head may have moved since the lookup: its own event reset the checks.
        GitPullRequest.objects.filter(pk=pull_request.pk, head_sha=sha).update(
            checks_conclusion=conclusion, failing_required_checks=failing
        )
