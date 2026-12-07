# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.utils import timezone

from plane.db.models import Issue
from plane.majelan.github.client import GithubError
from plane.majelan.github.comment import comment_body
from plane.majelan.github.config import get_config
from plane.majelan.github.handlers import HANDLERS
from plane.majelan.github.models import GitPullRequest, GitRepository, GitWorkItemLink
from plane.majelan.github.tasks import sync_bot_comment
from plane.tests.unit.majelan.github import payloads

pytestmark = pytest.mark.django_db

EMPTY = "<!-- majelan-plane-links -->\nNo linked work items in Plane."


@pytest.fixture(autouse=True)
def web_url(settings):
    settings.WEB_URL = "https://plane.example.test"


@pytest.fixture
def issues(project, states):
    return [
        Issue.objects.create(name=name, workspace=project.workspace, project=project, state=states["backlog"])
        for name in ("Add x", "Fix [y]", "Drop z")
    ]


def make_pr(private=True):
    repo = GitRepository.objects.create(
        github_id=1,
        full_name="example-org/app",
        default_branch="main",
        html_url="https://github.com/example-org/app",
        private=private,
    )
    return GitPullRequest.objects.create(
        repository=repo,
        number=1,
        title="PR",
        html_url="https://example.invalid/p",
        state="open",
        github_updated_at=timezone.now(),
    )


def link(pr, issue, automation=True):
    GitWorkItemLink.objects.create(issue=issue, pull_request=pr, automation=automation)


def test_creates_then_edits(issues, gh):
    pr = make_pr()
    link(pr, issues[0])
    gh.return_value.json.return_value = {"id": 555}
    sync_bot_comment(str(pr.id))
    assert gh.call_args.args == ("POST", "/repos/example-org/app/issues/1/comments")
    assert (
        "[MJP-1 Add x](https://plane.example.test/test-workspace/browse/MJP-1/)" in gh.call_args.kwargs["json"]["body"]
    )
    pr.refresh_from_db()
    assert pr.bot_comment_id == 555
    sync_bot_comment(str(pr.id))
    assert gh.call_args.args == ("PATCH", "/repos/example-org/app/issues/comments/555")


def test_public_repository_never_commented(issues, gh):
    pr = make_pr(private=False)
    link(pr, issues[0])
    sync_bot_comment(str(pr.id))
    gh.assert_not_called()


def test_no_links_no_comment(issues, gh):
    pr = make_pr()
    assert comment_body(pr) is None
    sync_bot_comment(str(pr.id))
    gh.assert_not_called()


def test_links_removed_edits_to_empty_text(issues, gh):
    pr = make_pr()
    GitPullRequest.objects.filter(pk=pr.pk).update(bot_comment_id=555)
    sync_bot_comment(str(pr.id))
    assert gh.call_args.args == ("PATCH", "/repos/example-org/app/issues/comments/555")
    assert gh.call_args.kwargs["json"] == {"body": EMPTY}


def test_deleted_comment_recreated(issues, gh):
    pr = make_pr()
    link(pr, issues[0])
    GitPullRequest.objects.filter(pk=pr.pk).update(bot_comment_id=555)
    created = gh.return_value
    created.json.return_value = {"id": 777}
    gh.side_effect = [GithubError(404, {"message": "Not Found"}), created]
    sync_bot_comment(str(pr.id))
    assert [c.args[0] for c in gh.call_args_list] == ["PATCH", "POST"]
    pr.refresh_from_db()
    assert pr.bot_comment_id == 777


def test_body_order_and_escaping(issues):
    pr = make_pr()
    link(pr, issues[0], automation=False)
    link(pr, issues[2])
    link(pr, issues[1])
    url = "https://plane.example.test/test-workspace/browse"
    assert comment_body(pr) == (
        "<!-- majelan-plane-links -->\n"
        "Linked work items in Plane:\n"
        f"- [MJP-2 Fix \\[y\\]]({url}/MJP-2/)\n"
        f"- [MJP-3 Drop z]({url}/MJP-3/)\n"
        f"- [MJP-1 Add x]({url}/MJP-1/)"
    )


def test_deleted_work_item_left_out(issues):
    pr = make_pr()
    link(pr, issues[0])
    Issue.objects.filter(pk=issues[0].pk).update(deleted_at=timezone.now())
    assert comment_body(pr) is None


def test_handler_enqueues_on_link_change(issues, mocker, django_capture_on_commit_callbacks):
    delay = mocker.patch("plane.majelan.github.tasks.sync_bot_comment.delay")
    event = {"action": "opened", "pull_request": payloads.pull_request(title="MJP-1"), "repository": payloads.repo()}
    with django_capture_on_commit_callbacks(execute=True):
        HANDLERS["pull_request"](get_config(), event)
    pr = GitPullRequest.objects.get()
    delay.assert_called_once_with(str(pr.id))
    with django_capture_on_commit_callbacks(execute=True):
        HANDLERS["pull_request"](get_config(), {**event, "action": "synchronize"})
    delay.assert_called_once()
    edited = payloads.pull_request(title="MJP-1 renamed", updated_at="2026-12-07T10:05:00Z")
    with django_capture_on_commit_callbacks(execute=True):
        HANDLERS["pull_request"](get_config(), {**event, "action": "edited", "pull_request": edited})
    assert delay.call_count == 2
