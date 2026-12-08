# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""GitHub-shaped payload builders for the integration tests"""


def repo(name="app", private=True, default_branch="main", id=1):
    return {
        "id": id,
        "name": name,
        "full_name": f"example-org/{name}",
        "private": private,
        "default_branch": default_branch,
        "html_url": f"https://github.com/example-org/{name}",
        "archived": False,
    }


def pull_request(
    number=1,
    title="",
    body="",
    head_ref="feature",
    state="open",
    draft=False,
    merged=False,
    merge_commit_sha=None,
    updated_at="2026-12-07T10:00:00Z",
    fork=False,
    commits=1,
    requested_reviewers=(),
    head_sha="a" * 40,
):
    base = repo()
    return {
        "number": number,
        "title": title,
        "body": body,
        "html_url": f"{base['html_url']}/pull/{number}",
        "state": state,
        "draft": draft,
        "merged": merged,
        "merged_at": "2026-12-07T11:00:00Z" if merged else None,
        "merge_commit_sha": merge_commit_sha,
        "updated_at": updated_at,
        "commits": commits,
        "user": {"login": "octocat"},
        "requested_reviewers": [{"login": login} for login in requested_reviewers],
        "head": {"ref": head_ref, "sha": head_sha, "repo": repo(name="fork", id=2) if fork else base},
        "base": {"ref": base["default_branch"], "repo": base},
    }


def push(ref, commits):
    return {"ref": ref, "repository": repo(), "commits": commits}


def deployment_status(state, environment, ref, sha, deployment_id=1, created_at="2026-12-07T12:00:00Z"):
    return {
        "action": "created",
        "deployment_status": {
            "state": state,
            "environment": environment,
            "target_url": f"https://github.com/example-org/app/actions/runs/{deployment_id}",
            "created_at": created_at,
        },
        "deployment": {
            "id": deployment_id,
            "environment": environment,
            "ref": ref,
            "sha": sha,
            "created_at": created_at,
        },
        "repository": repo(),
    }
