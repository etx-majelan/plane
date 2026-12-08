# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone

from plane.majelan.github import client
from plane.majelan.github.automation import advance
from plane.majelan.github.config import get_config
from plane.majelan.github.handlers import HANDLERS, upsert_repository
from plane.majelan.github.models import GitDeployment, GitRepository, GitWorkItemStage
from plane.majelan.github.tasks import seed_repository_deployments
from plane.tests.unit.majelan.github import payloads

pytestmark = pytest.mark.django_db

COMPARE = "/repos/example-org/app/compare/{}...{}"


@pytest.fixture
def github(gh):
    """GitHub answers from a {path: json} map; any other path answers 404"""
    routes = {}

    def answer(method, path, **kwargs):
        if path not in routes:
            raise client.GithubError(404, {"message": "Not Found"})
        return Mock(links={}, **{"json.return_value": routes[path]})

    gh.side_effect = answer
    return routes


@pytest.fixture
def spy(mocker):
    return mocker.patch("plane.majelan.github.handlers.advance", wraps=advance)


def ago(**delta):
    return (timezone.now() - timedelta(**delta)).isoformat()


def deploy(sha, deployment_id, hours_ago, state="success", environment="production", ref="main"):
    payload = payloads.deployment_status(state, environment, ref, sha, deployment_id, created_at=ago(hours=hours_ago))
    HANDLERS["deployment_status"](get_config(), payload)


def commit(sha, message):
    return {"sha": sha, "commit": {"message": message}}


def compare(github, base, head, commits, status="ahead"):
    github[COMPARE.format(base, head)] = {"status": status, "commits": commits}


def stages(issue):
    return list(GitWorkItemStage.objects.filter(issue=issue).values_list("stage", "deployment__github_id"))


def state_group(issue):
    issue.refresh_from_db()
    return issue.state.group


def test_non_success_ignored(github, gh):
    deploy("a" * 40, 1, 1, state="failure")
    assert not GitDeployment.objects.exists()
    gh.assert_not_called()


def test_unknown_environment_ignored(github, gh):
    deploy("a" * 40, 1, 1, environment="preview")
    assert not GitDeployment.objects.exists()
    gh.assert_not_called()


def test_branch_ref_ignored(github, gh):
    deploy("a" * 40, 1, 1, ref="feature/x")
    assert not GitDeployment.objects.exists()
    assert gh.call_args.args == ("GET", "/repos/example-org/app/git/ref/tags/feature/x")


def test_tag_ref_counts(github):
    github["/repos/example-org/app/git/ref/tags/v1.2.0"] = {"ref": "refs/tags/v1.2.0"}
    deploy("a" * 40, 1, 1, ref="v1.2.0")
    assert GitDeployment.objects.get().ref == "v1.2.0"


def test_first_deployment_is_baseline(issues, github, gh):
    deploy("a" * 40, 1, 1)
    stored = GitDeployment.objects.get()
    assert (stored.stage, stored.environment, stored.sha) == ("production", "production", "a" * 40)
    assert not GitWorkItemStage.objects.exists()
    gh.assert_not_called()


def test_commit_key_gets_stage_without_transition(issues, github, spy):
    deploy("a" * 40, 1, 2, environment="app-staging")
    compare(github, "a" * 40, "b" * 40, [commit("c" * 40, "MJP-1: fix the thing")])
    deploy("b" * 40, 2, 1, environment="app-staging")
    assert stages(issues[0]) == [("staging", 2)]
    assert state_group(issues[0]) == "backlog"
    spy.assert_not_called()


def test_merged_pr_automation_link_moves_to_production(issues, github, spy):
    deploy("a" * 40, 1, 2)
    merged = payloads.pull_request(
        title="MJP-1", body="See MJP-2", state="closed", merged=True, merge_commit_sha="m" * 40
    )
    HANDLERS["pull_request"](get_config(), {"action": "closed", "pull_request": merged, "repository": payloads.repo()})
    assert state_group(issues[0]) == "backlog"  # the repository deploys: the merge alone does not complete
    compare(github, "a" * 40, "b" * 40, [commit("m" * 40, "Squash merge (#1)")])
    deploy("b" * 40, 2, 1)
    assert stages(issues[0]) == [("production", 2)]
    assert state_group(issues[0]) == "completed"
    assert stages(issues[1]) == [("production", 2)]
    assert state_group(issues[1]) == "backlog"


def test_rollback_marks_nothing(issues, github):
    deploy("b" * 40, 1, 2)
    compare(github, "b" * 40, "a" * 40, [commit("c" * 40, "MJP-1")], status="behind")
    deploy("a" * 40, 2, 1)
    assert GitDeployment.objects.count() == 2
    assert not GitWorkItemStage.objects.exists()


def test_stage_recorded_once(issues, github):
    deploy("a" * 40, 1, 3)
    compare(github, "a" * 40, "b" * 40, [commit("c" * 40, "MJP-1")])
    deploy("b" * 40, 2, 2)
    compare(github, "b" * 40, "d" * 40, [commit("e" * 40, "MJP-1 again")])
    deploy("d" * 40, 3, 1)
    assert stages(issues[0]) == [("production", 2)]


def test_production_updates_repository(github):
    deploy("a" * 40, 1, 1)
    repo = GitRepository.objects.get()
    assert repo.last_production_deployed_at == GitDeployment.objects.get().deployed_at


def test_staging_leaves_repository(github):
    deploy("a" * 40, 1, 1, environment="staging")
    assert GitRepository.objects.get().last_production_deployed_at is None


def test_redelivery_ignored(issues, github, gh):
    deploy("a" * 40, 1, 2)
    compare(github, "a" * 40, "b" * 40, [commit("c" * 40, "MJP-1")])
    deploy("b" * 40, 2, 1)
    deploy("b" * 40, 2, 1)
    assert GitDeployment.objects.count() == 2
    assert [c.args[1] for c in gh.call_args_list] == [COMPARE.format("a" * 40, "b" * 40)]


def test_late_older_deployment_compares_with_its_predecessor(issues, github):
    deploy("a" * 40, 1, 3)
    compare(github, "a" * 40, "d" * 40, [])
    deploy("d" * 40, 3, 1)
    compare(github, "a" * 40, "b" * 40, [commit("c" * 40, "MJP-1")])
    deploy("b" * 40, 2, 2)
    assert stages(issues[0]) == [("production", 2)]


@pytest.fixture
def repository():
    repo = payloads.repo()
    return GitRepository.objects.create(
        github_id=repo["id"], full_name=repo["full_name"], default_branch="main", html_url=repo["html_url"]
    )


def deployment(environment, ref, days_ago):
    return {"environment": environment, "ref": ref, "created_at": ago(days=days_ago)}


def test_seed_finds_recent_production(repository, paginate, github):
    paginate.return_value = [deployment("staging", "main", 1), deployment("production", "main", 10)]
    seed_repository_deployments(str(repository.id))
    repository.refresh_from_db()
    assert repository.deployments_seeded
    assert timezone.now() - repository.last_production_deployed_at > timedelta(days=9)
    assert paginate.call_args.args == ("/repos/example-org/app/deployments",)


def test_seed_ignores_old_and_non_counting(repository, paginate, github):
    paginate.return_value = [deployment("prod", "feature/x", 5), deployment("production", "main", 100)]
    seed_repository_deployments(str(repository.id))
    repository.refresh_from_db()
    assert repository.deployments_seeded
    assert repository.last_production_deployed_at is None


def test_seed_runs_once(repository, paginate):
    GitRepository.objects.filter(pk=repository.pk).update(deployments_seeded=True)
    seed_repository_deployments(str(repository.id))
    paginate.assert_not_called()


def test_new_repository_enqueues_seed(mocker, django_capture_on_commit_callbacks):
    delay = mocker.patch("plane.majelan.github.tasks.seed_repository_deployments.delay")
    with django_capture_on_commit_callbacks(execute=True):
        repo, _ = upsert_repository(payloads.repo())
        upsert_repository(payloads.repo())
    delay.assert_called_once_with(str(repo.id))


def merge_first_seen():
    merged = payloads.pull_request(title="MJP-1", state="closed", merged=True, merge_commit_sha="m" * 40)
    HANDLERS["pull_request"](get_config(), {"action": "closed", "pull_request": merged, "repository": payloads.repo()})


def test_first_merge_seeds_before_completing(issues, paginate, spy):
    paginate.return_value = [deployment("production", "main", 10)]
    merge_first_seen()
    assert [c.args[1] for c in spy.call_args_list] == ["merged"]
    assert state_group(issues[0]) == "backlog"
    assert GitRepository.objects.get().deployments_seeded


def test_first_merge_without_deployments_answer_does_not_complete(issues, paginate, spy):
    paginate.side_effect = client.GithubError(502, "{}")
    merge_first_seen()
    assert [c.args[1] for c in spy.call_args_list] == ["merged"]
    assert state_group(issues[0]) == "backlog"
    assert not GitRepository.objects.get().deployments_seeded
