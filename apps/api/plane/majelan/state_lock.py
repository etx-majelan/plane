# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""State locks: an automation that drives a work item's state locks it against changes by hand (INFRA-123).

A lock is a fork setting on the work item naming its source. It holds while the source's check says it still drives
the item; project admins can always change the state. Automations save the state directly, not through the upstream
serializers that call check_state_change, so they keep moving the item."""

from collections.abc import Iterable

from crum import get_current_user
from django.db.models import Q
from rest_framework.serializers import ValidationError

from plane.db.models import Issue, ProjectMember
from plane.majelan.fork_settings import get_setting, set_setting
from plane.majelan.github.models import GitPullRequest, GitWorkItemLink

LOCK_KEY = "state_lock"
ADMIN = 20


def _github_drives(issue) -> bool:
    """A pull request linked for automation (directly or by its head branch) that is not closed unmerged"""
    # From the links' own manager, so that a soft-deleted link (key dropped from a title) no longer counts
    links = GitWorkItemLink.objects.filter(issue=issue, automation=True)
    heads = Q()
    for repository_id, name in links.filter(branch__isnull=False).values_list("branch__repository_id", "branch__name"):
        heads |= Q(repository_id=repository_id, head_ref=name)
    pull_request_ids = links.filter(pull_request__isnull=False).values("pull_request_id")
    return (
        GitPullRequest.objects.exclude(state=GitPullRequest.State.CLOSED)
        .filter(Q(id__in=pull_request_ids) | heads)
        .exists()
    )


# source -> (why the state is locked, whether the source still drives the item)
SOURCES = {
    "github": (
        "The state follows the linked pull request: GitHub drives it. A project admin can still change it.",
        _github_drives,
    ),
}


def lock_state(issue_ids: Iterable, source: str) -> None:
    for issue in Issue.objects.filter(id__in=list(issue_ids)):
        set_setting(issue, LOCK_KEY, {"source": source})


def state_lock(issue) -> str | None:
    """The source holding the work item's state, or None when the state is free"""
    source = (get_setting(issue, LOCK_KEY) or {}).get("source")
    return source if source in SOURCES and SOURCES[source][1](issue) else None


def check_state_change(field: str, instance, state) -> None:
    """Called by upstream issue serializers: a person other than a project admin cannot change a locked state.
    No current user (a task, the shell) is an automation and is let through."""
    if instance is None or state is None or state.pk == instance.state_id:
        return
    user = get_current_user()
    if user is None or not user.is_authenticated:
        return
    source = state_lock(instance)
    if source is None:
        return
    if ProjectMember.objects.filter(project_id=instance.project_id, member=user, role=ADMIN, is_active=True).exists():
        return
    raise ValidationError({field: [SOURCES[source][0]], "state_lock": [source]})
