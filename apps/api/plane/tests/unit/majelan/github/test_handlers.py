# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.utils import timezone

from plane.majelan.github.automation import advance
from plane.majelan.github.client import GithubError
from plane.majelan.github.config import get_config
from plane.majelan.github.handlers import HANDLERS
from plane.majelan.github.models import GitBranch, GitCommit, GitPullRequest, GitRepository, GitWorkItemLink
from plane.tests.unit.majelan.github import payloads

pytestmark = pytest.mark.django_db


@pytest.fixture
def spy(mocker):
    return mocker.patch("plane.majelan.github.handlers.advance", wraps=advance)


def handle(event, payload):
    HANDLERS[event](get_config(), payload)


def pr_event(action, **pr):
    return {"action": action, "pull_request": payloads.pull_request(**pr), "repository": payloads.repo()}


def review_event(login, state, action="submitted", **pr):
    return {
        "action": action,
        "review": {"state": state, "user": {"login": login}},
        "pull_request": payloads.pull_request(**pr),
        "repository": payloads.repo(),
    }


def links(issue):
    return {
        (link.pull_request_id is not None, link.branch_id is not None, link.commit_id is not None, link.automation)
        for link in GitWorkItemLink.objects.filter(issue=issue)
    }


def state_group(issue):
    issue.refresh_from_db()
    return issue.state.group


def later(minutes):
    return f"2026-12-07T10:{minutes:02d}:00Z"


def test_pr_opened_links_and_starts(issues):
    handle("pull_request", pr_event("opened", title="MJP-1 Add x", body="see MJP-2"))
    pr = GitPullRequest.objects.get()
    assert (pr.title, pr.state, pr.author_login, pr.head_ref) == ("MJP-1 Add x", "open", "octocat", "feature")
    assert links(issues[0]) == {(True, False, False, True)}
    assert links(issues[1]) == {(True, False, False, False)}
    assert state_group(issues[0]) == "started"
    assert state_group(issues[1]) == "backlog"


def test_pr_from_fork_ignored(issues, spy):
    handle("pull_request", pr_event("opened", title="MJP-1", fork=True))
    assert not GitPullRequest.objects.exists()
    assert not GitRepository.objects.exists()
    assert not GitWorkItemLink.objects.exists()
    spy.assert_not_called()


def test_pr_edit_drops_removed_key(issues):
    handle("pull_request", pr_event("opened", title="MJP-1"))
    handle("pull_request", pr_event("edited", title="MJP-3", updated_at=later(5)))
    assert links(issues[0]) == set()
    assert state_group(issues[0]) == "started"
    assert links(issues[2]) == {(True, False, False, True)}


def test_older_snapshot_ignored(issues):
    handle("pull_request", pr_event("closed", title="MJP-1", state="closed", updated_at=later(30)))
    handle("pull_request", pr_event("opened", title="MJP-2", updated_at=later(0)))
    pr = GitPullRequest.objects.get()
    assert (pr.state, pr.title) == ("closed", "MJP-1")
    assert links(issues[1]) == set()
    assert state_group(issues[0]) == "backlog"


def test_merge_without_recent_production_completes(issues, spy, paginate):
    handle("pull_request", pr_event("closed", title="MJP-1", state="closed", merged=True, merge_commit_sha="m" * 40))
    pr = GitPullRequest.objects.get()
    assert (pr.state, pr.merge_commit_sha) == ("merged", "m" * 40)
    assert [c.args[1] for c in spy.call_args_list] == ["merged", "production"]
    assert state_group(issues[0]) == "completed"


def test_merge_with_recent_production_only_merged(issues, spy, paginate):
    repo = payloads.repo()
    GitRepository.objects.create(
        github_id=repo["id"],
        full_name=repo["full_name"],
        default_branch="main",
        html_url=repo["html_url"],
        last_production_deployed_at=timezone.now() - timedelta(days=10),
    )
    handle("pull_request", pr_event("closed", title="MJP-1", state="closed", merged=True))
    assert [c.args[1] for c in spy.call_args_list] == ["merged"]
    assert GitRepository.objects.get().last_production_deployed_at is not None


def test_link_only_repository(issues, spy, monkeypatch):
    monkeypatch.setenv("MX_GITHUB_LINK_ONLY_REPOSITORIES", "example-org/app")
    handle("create", {"ref": "feat/MJP-2-x", "ref_type": "branch", "repository": payloads.repo()})
    handle("pull_request", pr_event("opened", title="MJP-1", head_ref="feat/MJP-2-x"))
    assert links(issues[0]) == {(True, False, False, False)}
    assert links(issues[1]) == {(True, False, False, False), (False, True, False, False)}
    spy.assert_not_called()


def test_review_approved(issues, spy):
    handle("pull_request", pr_event("opened", title="MJP-1"))
    handle("pull_request_review", review_event("alice", "approved", title="MJP-1"))
    handle("pull_request_review", review_event("bob", "approved", title="MJP-1"))
    assert GitPullRequest.objects.get().reviews == {"alice": "APPROVED", "bob": "APPROVED"}
    assert [c.args[1] for c in spy.call_args_list].count("approved") == 2
    handle("pull_request_review", review_event("bob", "commented", title="MJP-1"))
    assert GitPullRequest.objects.get().reviews == {"alice": "APPROVED", "bob": "APPROVED"}
    spy.reset_mock()
    handle("pull_request_review", review_event("carol", "changes_requested", title="MJP-1"))
    assert GitPullRequest.objects.get().reviews["carol"] == "CHANGES_REQUESTED"
    assert "approved" not in [c.args[1] for c in spy.call_args_list]


def test_review_changes_requested(issues, spy):
    handle("pull_request", pr_event("opened", title="MJP-1"))
    handle("pull_request_review", review_event("alice", "changes_requested", title="MJP-1"))
    assert spy.call_args.args == ([issues[0].id], "changes_requested")
    spy.reset_mock()
    # Only a submitted review that asks for changes moves the work item: not a comment, not an edit.
    handle("pull_request_review", review_event("bob", "commented", title="MJP-1"))
    handle("pull_request_review", review_event("alice", "changes_requested", action="edited", title="MJP-1"))
    spy.assert_not_called()


def test_dismissed_review_does_not_block_approval(issues, spy):
    handle("pull_request", pr_event("opened", title="MJP-1"))
    handle("pull_request_review", review_event("alice", "changes_requested", title="MJP-1"))
    handle("pull_request_review", review_event("alice", "dismissed", action="dismissed", title="MJP-1"))
    spy.reset_mock()
    handle("pull_request_review", review_event("bob", "approved", title="MJP-1"))
    assert spy.call_args.args[1] == "approved"


def test_review_requested_moves_branch_links_too(issues, spy):
    handle("create", {"ref": "feat/MJP-2-x", "ref_type": "branch", "repository": payloads.repo()})
    handle("pull_request", pr_event("opened", title="MJP-1", head_ref="feat/MJP-2-x"))
    spy.reset_mock()
    handle("pull_request", pr_event("review_requested", title="MJP-1", head_ref="feat/MJP-2-x"))
    assert spy.call_args.args[1] == "review_requested"
    assert set(spy.call_args.args[0]) == {issues[0].id, issues[1].id}


def test_key_added_by_edit_starts(issues):
    handle("pull_request", pr_event("opened", title="Add x"))
    handle("pull_request", pr_event("edited", title="MJP-1 Add x", updated_at=later(5)))
    assert state_group(issues[0]) == "started"


def test_branch_create_and_delete(issues):
    handle("create", {"ref": "feat/MJP-1-x", "ref_type": "branch", "repository": payloads.repo()})
    branch = GitBranch.objects.get()
    assert (branch.name, branch.html_url) == ("feat/MJP-1-x", "https://github.com/example-org/app/tree/feat/MJP-1-x")
    assert links(issues[0]) == {(False, True, False, True)}
    assert state_group(issues[0]) == "started"
    handle("delete", {"ref": "feat/MJP-1-x", "ref_type": "branch", "repository": payloads.repo()})
    assert GitBranch.objects.get().ref_deleted_at is not None


def test_unkeyed_branch_not_stored(issues):
    handle("create", {"ref": "chore/deps", "ref_type": "branch", "repository": payloads.repo()})
    handle("create", {"ref": "MJP-1", "ref_type": "tag", "repository": payloads.repo()})
    assert not GitBranch.objects.exists()


def test_push_stores_keyed_commits_only(issues):
    commit = {
        "id": "c" * 40,
        "message": "MJP-1 fix the thing\n\nlong body",
        "url": "https://github.com/example-org/app/commit/" + "c" * 40,
        "timestamp": "2026-12-07T10:00:00Z",
        "author": {"username": "octocat"},
    }
    other = {**commit, "id": "d" * 40, "message": "chore: bump"}
    handle("push", payloads.push("refs/heads/main", [commit, other]))
    stored = GitCommit.objects.get()
    assert (stored.sha, stored.message, stored.author_login) == ("c" * 40, "MJP-1 fix the thing", "octocat")
    assert links(issues[0]) == {(False, False, True, False)}
    assert state_group(issues[0]) == "backlog"
    assert not GitBranch.objects.exists()


def test_push_stores_unknown_keyed_branch(issues):
    handle("push", payloads.push("refs/heads/feat/MJP-1-x", []))
    assert GitBranch.objects.get().name == "feat/MJP-1-x"
    assert links(issues[0]) == {(False, True, False, True)}


def test_new_head_resets_checks(issues):
    handle("pull_request", pr_event("opened", title="MJP-1"))
    GitPullRequest.objects.update(checks_conclusion="failure", failing_required_checks=["lint"])
    handle("pull_request", pr_event("synchronize", title="MJP-1", head_sha="b" * 40, updated_at=later(5)))
    pr = GitPullRequest.objects.get()
    assert (pr.head_sha, pr.checks_conclusion, pr.failing_required_checks) == ("b" * 40, None, [])


def run(name, status="COMPLETED", conclusion="SUCCESS", required=False):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion, "isRequired": required}


def rollup(*contexts):
    commit = {"commit": {"statusCheckRollup": {"contexts": {"nodes": list(contexts)}}}}
    return {"data": {"repository": {"pullRequest": {"commits": {"nodes": [commit]}}}}}


def check_suite_event():
    return {"action": "completed", "check_suite": {"head_sha": "a" * 40}, "repository": payloads.repo()}


@pytest.mark.parametrize(
    "contexts, expected",
    [
        ([run("lint", conclusion="FAILURE", required=True), run("sonar", conclusion="FAILURE")], ("failure", ["lint"])),
        ([run("lint", required=True), run("sonar", conclusion="FAILURE")], ("success", [])),
        ([run("lint", status="IN_PROGRESS", conclusion=None, required=True)], ("pending", [])),
        (
            [{"__typename": "StatusContext", "context": "ci/legacy", "state": "ERROR", "isRequired": True}],
            ("failure", ["ci/legacy"]),
        ),
    ],
)
def test_check_suite_stores_failing_required_checks(issues, gh, contexts, expected):
    handle("pull_request", pr_event("opened", title="MJP-1"))
    gh.return_value.json.return_value = rollup(*contexts)
    handle("check_suite", check_suite_event())
    assert gh.call_args.args[:2] == ("POST", "/graphql")
    assert gh.call_args.kwargs["json"]["variables"] == {"owner": "example-org", "name": "app", "number": 1}
    pr = GitPullRequest.objects.get()
    assert (pr.checks_conclusion, pr.failing_required_checks) == expected


def test_check_suite_clears_failure_once_the_check_passes(issues, gh):
    handle("pull_request", pr_event("opened", title="MJP-1"))
    gh.return_value.json.return_value = rollup(run("lint", conclusion="FAILURE", required=True))
    handle("check_suite", check_suite_event())
    gh.return_value.json.return_value = rollup(run("lint", required=True))
    handle("check_suite", check_suite_event())
    pr = GitPullRequest.objects.get()
    assert (pr.checks_conclusion, pr.failing_required_checks) == ("success", [])


@pytest.mark.parametrize(
    "state, contexts, expected",
    [
        ("SUCCESS", [run("lint", required=True)], ("success", [])),
        ("FAILURE", [run("lint", conclusion="FAILURE", required=True)], ("failure", ["lint"])),
        ("FAILURE", [run("lint", required=True)], (None, [])),
    ],
)
def test_check_suite_without_the_commit_statuses_permission(issues, gh, state, contexts, expected):
    handle("pull_request", pr_event("opened", title="MJP-1"))
    data = rollup(*contexts, None)
    data["data"]["repository"]["pullRequest"]["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["state"] = state
    path = ["repository", "pullRequest", "commits", "nodes", 0, "commit", "statusCheckRollup", "contexts", "nodes", 1]
    data["errors"] = [{"type": "FORBIDDEN", "path": path, "message": "Resource not accessible by integration"}]
    gh.return_value.json.return_value = data
    handle("check_suite", check_suite_event())
    pr = GitPullRequest.objects.get()
    assert (pr.checks_conclusion, pr.failing_required_checks) == expected


def test_check_suite_graphql_errors_raise(issues, gh):
    handle("pull_request", pr_event("opened", title="MJP-1"))
    gh.return_value.json.return_value = {"errors": [{"message": "boom"}]}
    with pytest.raises(GithubError):
        handle("check_suite", check_suite_event())
