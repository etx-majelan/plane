# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""State locks: an automation that drives a work item's state locks it against changes by hand (INFRA-123).

A lock is a fork setting on the work item naming its source. It holds while the source's check says it still drives
the item; project admins can always change the state. Automations save the state directly, not through the upstream
serializers that call check_state_change, so they keep moving the item."""

from collections.abc import Iterable

from crum import get_current_user
from django.db.models import F, Q
from rest_framework.serializers import ValidationError

from plane.db.models import Issue, ProjectMember
from plane.majelan.fork_settings import get_setting, set_setting
from plane.majelan.github.models import GitPullRequest

LOCK_KEY = "state_lock"
ADMIN = 20


def _github_drives(issue) -> bool:
    """A pull request linked for automation (directly or by its head branch) that is not closed unmerged"""
    return (
        GitPullRequest.objects.exclude(state=GitPullRequest.State.CLOSED)
        .filter(
            Q(links__issue=issue, links__automation=True)
            | Q(
                repository__branches__links__issue=issue,
                repository__branches__links__automation=True,
                repository__branches__name=F("head_ref"),
            )
        )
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
