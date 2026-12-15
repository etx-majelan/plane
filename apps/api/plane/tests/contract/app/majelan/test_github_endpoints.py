# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Issue, ProjectMember, State, User, WorkspaceMember
from plane.majelan.github import client
from plane.majelan.github.models import (
    GitBranch,
    GitCommit,
    GitDeployment,
    GitPullRequest,
    GitRepository,
    GitWorkItemLink,
    GitWorkItemStage,
)
from plane.majelan.workspace_automations import GITHUB, set_mapping
from plane.tests.contract.api.majelan.conftest import foreign_project  # noqa: F401
from plane.tests.unit.majelan.github.conftest import gh, github_env, paginate, private_key_pem  # noqa: F401

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

DEV = "/api/workspaces/{slug}/projects/{pid}/issues/{issue}/development/"
REPOS = "/api/workspaces/{slug}/github/repositories/"
SETTINGS = "/api/workspaces/{slug}/projects/{pid}/github/"
INSTALLATION = [
    {"id": 1, "full_name": "example-org/app", "default_branch": "main", "private": True, "archived": False},
    {"id": 3, "full_name": "example-org/old", "default_branch": "main", "private": True, "archived": True},
]


def client_for(project, role, username):
    user = User.objects.create(email=f"{username}@plane.so", username=username, first_name="X", last_name="X")
    WorkspaceMember.objects.create(workspace=project.workspace, member=user, role=role)
    ProjectMember.objects.create(project=project, member=user, role=role, is_active=True)
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def issue(project, states):  # noqa: F811
    return Issue.objects.create(
        name="Add export", workspace=project.workspace, project=project, state=states["backlog"]
    )


@pytest.fixture
def github(gh, paginate):  # noqa: F811
    """GitHub answers from a {(method, path): json or GithubError} map; the installation has INSTALLATION"""
    routes = {}

    def answer(method, path, **kwargs):
        result = routes.get((method, path), client.GithubError(404, {"message": "Not Found"}))
        if isinstance(result, Exception):
            raise result
        return Mock(links={}, **{"json.return_value": result})

    gh.side_effect = answer
    paginate.return_value = INSTALLATION
    return routes


def dev_url(issue):
    return DEV.format(slug=issue.workspace.slug, pid=issue.project_id, issue=issue.id)


def settings_url(project):
    return SETTINGS.format(slug=project.workspace.slug, pid=project.id)


def test_development_lists_linked_objects(session_client, issue):
    repo = GitRepository.objects.create(
        github_id=1, full_name="example-org/app", default_branch="main", html_url="https://github.com/example-org/app"
    )
    pr = GitPullRequest.objects.create(
        repository=repo,
        number=7,
        title="MJP-1 add export",
        html_url=f"{repo.html_url}/pull/7",
        state="open",
        author_login="octocat",
        head_ref="MJP-1-add-export",
        head_sha="a" * 40,
        checks_conclusion="success",
        reviews={"alice": "APPROVED"},
        requested_reviewers=["bob"],
        commits_count=2,
        github_updated_at=timezone.now(),
    )
    head, other, gone = (
        GitBranch.objects.create(repository=repo, name=name, html_url=f"{repo.html_url}/tree/{name}", ref_deleted_at=at)
        for name, at in (("MJP-1-add-export", None), ("MJP-1-other", None), ("MJP-1-gone", timezone.now()))
    )
    commit = GitCommit.objects.create(
        repository=repo, sha="c" * 40, message="MJP-1 fix", html_url=f"{repo.html_url}/commit/{'c' * 40}"
    )
    for field, target, automation in (
        ("pull_request", pr, True),
        ("branch", head, True),
        ("branch", other, True),
        ("branch", gone, True),
        ("commit", commit, False),
    ):
        GitWorkItemLink.objects.create(issue=issue, automation=automation, **{field: target})
    deployment = GitDeployment.objects.create(
        repository=repo,
        github_id=1,
        environment="prod",
        stage="production",
        sha="d" * 40,
        ref="main",
        html_url=f"{repo.html_url}/actions/runs/1",
        deployed_at=timezone.now(),
    )
    GitWorkItemStage.objects.create(issue=issue, stage="production", deployment=deployment, reached_at=timezone.now())

    response = session_client.get(dev_url(issue))

    assert response.status_code == status.HTTP_200_OK, response.content
    data = response.json()
    assert (data["configured"], data["branch_suffix"]) == (True, "MJP-1-add-export")
    [pull_request] = data["pull_requests"]
    assert pull_request["id"] == str(pr.id)
    assert {k: pull_request[k] for k in ("repository", "number", "approved", "checks_conclusion", "automation")} == {
        "repository": "example-org/app",
        "number": 7,
        "approved": True,
        "checks_conclusion": "success",
        "automation": True,
    }
    assert pull_request["requested_reviewers"] == ["bob"]
    assert pull_request["failing_required_checks"] == []
    assert [(b["name"], b["repository"], b["automation"]) for b in data["branches"]] == [
        ("MJP-1-other", "example-org/app", True)
    ]
    assert [(c["sha"], c["message"]) for c in data["commits"]] == [("c" * 40, "MJP-1 fix")]
    assert [(s["stage"], s["environment"], s["html_url"]) for s in data["stages"]] == [
        ("production", "prod", deployment.html_url)
    ]


def test_development_not_configured(session_client, issue, monkeypatch):
    monkeypatch.delenv("MX_GITHUB_APP_ID")

    data = session_client.get(dev_url(issue)).json()

    assert data["configured"] is False
    assert [data[k] for k in ("pull_requests", "branches", "commits", "stages")] == [[], [], [], []]


def test_development_guest_forbidden(project, issue):  # noqa: F811
    guest = client_for(project, 5, "guest")
    assert guest.get(dev_url(issue)).status_code == status.HTTP_403_FORBIDDEN


@pytest.fixture
def advance(mocker):
    return mocker.patch("plane.majelan.github.views.advance")


def create_branch(api, issue, repository_id=1, name="feat/MJP-1-add-export"):
    return api.post(dev_url(issue) + "branches/", {"repository_id": repository_id, "name": name}, format="json")


def test_create_branch(session_client, issue, github, gh, advance):  # noqa: F811
    github[("GET", "/repos/example-org/app/git/ref/heads/main")] = {"object": {"sha": "h" * 40}}
    github[("POST", "/repos/example-org/app/git/refs")] = {"ref": "refs/heads/feat/MJP-1-add-export"}

    response = create_branch(session_client, issue)

    assert response.status_code == status.HTTP_201_CREATED, response.content
    assert response.json() == {
        "name": "feat/MJP-1-add-export",
        "html_url": "https://github.com/example-org/app/tree/feat/MJP-1-add-export",
    }
    assert gh.call_args.kwargs["json"] == {"ref": "refs/heads/feat/MJP-1-add-export", "sha": "h" * 40}
    branch = GitBranch.objects.get(name="feat/MJP-1-add-export")
    assert branch.repository.github_id == 1
    assert GitWorkItemLink.objects.get(branch=branch).issue_id == issue.id
    assert GitWorkItemLink.objects.get(branch=branch).automation is True
    advance.assert_called_once_with([issue.id], "opened")


def test_create_branch_exists_is_409(session_client, issue, github, advance):
    github[("GET", "/repos/example-org/app/git/ref/heads/main")] = {"object": {"sha": "h" * 40}}
    github[("POST", "/repos/example-org/app/git/refs")] = client.GithubError(
        422, {"message": "Reference already exists"}
    )

    assert create_branch(session_client, issue).status_code == status.HTTP_409_CONFLICT
    assert not GitBranch.objects.exists()
    advance.assert_not_called()


@pytest.mark.parametrize("name", ["a b", "x..y", "", None])
def test_create_branch_invalid_name_is_400(session_client, issue, github, gh, name):  # noqa: F811
    assert create_branch(session_client, issue, name=name).status_code == status.HTTP_400_BAD_REQUEST
    gh.assert_not_called()


@pytest.mark.parametrize("repository_id", [99, 3, "1"])
def test_create_branch_unknown_repository_is_400(session_client, issue, github, gh, repository_id):  # noqa: F811
    assert create_branch(session_client, issue, repository_id).status_code == status.HTTP_400_BAD_REQUEST
    gh.assert_not_called()


def test_repositories_cached(session_client, workspace, github, paginate):  # noqa: F811
    url = REPOS.format(slug=workspace.slug)

    first, second = session_client.get(url), session_client.get(url)

    assert first.status_code == status.HTTP_200_OK, first.content
    assert (
        first.json()
        == second.json()
        == [{"id": 1, "full_name": "example-org/app", "default_branch": "main", "private": True}]
    )
    paginate.assert_called_once()
    assert paginate.call_args.args == ("/installation/repositories",)


def test_settings_defaults(session_client, project, states, github):  # noqa: F811
    response = session_client.get(settings_url(project))

    assert response.status_code == status.HTTP_200_OK, response.content
    assert response.json() == {
        "repository_ids": [],
        "state_mapping": {
            "opened": str(states["started"].id),
            "review_requested": None,
            "changes_requested": None,
            "approved": None,
            "merged": None,
            "staging": None,
            "production": str(states["completed"].id),
        },
        "state_mapping_imposed": False,
    }


def test_settings_patch_member_forbidden(project, states, github):  # noqa: F811
    member = client_for(project, 15, "member")
    response = member.patch(settings_url(project), {"repository_ids": [1]}, format="json")
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert member.get(settings_url(project)).status_code == status.HTTP_200_OK


def test_settings_patch_rejects_other_project_state(session_client, project, other_project, states, github):  # noqa: F811
    foreign_state = State.objects.create(
        project=other_project, workspace=other_project.workspace, name="Done", group="completed", color="#000000"
    )
    url = settings_url(project)

    for body in (
        {"state_mapping": {"merged": str(foreign_state.id)}},
        {"state_mapping": {"merged": "not-a-uuid"}},
        {"state_mapping": {"deployed": None}},
        {"state_mapping": {"merged": ["x"]}},
        {"state_mapping": ["merged"]},
        {"repository_ids": [3]},
        {"repository_ids": "1"},
    ):
        assert session_client.patch(url, body, format="json").status_code == status.HTTP_400_BAD_REQUEST, body
    assert session_client.get(url).json()["state_mapping"]["merged"] is None


def test_settings_mapping_imposed_by_workspace(session_client, project, states, github):  # noqa: F811
    set_mapping(project.workspace, GITHUB, ("opened",), {"opened": None})
    url = settings_url(project)
    assert session_client.get(url).json()["state_mapping_imposed"] is True
    response = session_client.patch(url, {"state_mapping": {"opened": None}}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert session_client.patch(url, {"repository_ids": [1]}, format="json").status_code == status.HTTP_200_OK


def test_settings_patch_roundtrip(session_client, project, states, github):  # noqa: F811
    url = settings_url(project)
    body = {"repository_ids": [1], "state_mapping": {"merged": str(states["completed"].id), "opened": None}}

    response = session_client.patch(url, body, format="json")

    assert response.status_code == status.HTTP_200_OK, response.content
    expected = {
        "repository_ids": [1],
        "state_mapping": {
            "opened": None,
            "review_requested": None,
            "changes_requested": None,
            "approved": None,
            "merged": str(states["completed"].id),
            "staging": None,
            "production": str(states["completed"].id),
        },
        "state_mapping_imposed": False,
    }
    assert response.json() == expected
    assert session_client.get(url).json() == expected
    assert GitRepository.objects.get().full_name == "example-org/app"


def test_wrong_workspace_is_404(session_client, foreign_project, github):  # noqa: F811
    slug = foreign_project.workspace.slug
    item = Issue.objects.create(name="X", workspace=foreign_project.workspace, project=foreign_project)

    assert session_client.get(REPOS.format(slug=slug)).status_code == status.HTTP_404_NOT_FOUND
    assert session_client.get(settings_url(foreign_project)).status_code == status.HTTP_404_NOT_FOUND
    assert create_branch(session_client, item).status_code == status.HTTP_404_NOT_FOUND
    assert session_client.get(dev_url(item)).json()["configured"] is False
