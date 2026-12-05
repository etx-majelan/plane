# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import transaction
from django.utils import timezone

from plane.db.models import ProjectMember, WorkspaceMember
from plane.majelan.members import notify_membership


def reactivate_suspended_memberships(user):
    """An SSO login lifts the user's workspace suspensions, and their project memberships there."""
    now = timezone.now()
    with transaction.atomic():
        suspended = WorkspaceMember.objects.filter(member=user, is_active=False)
        workspace_ids = list(suspended.values_list("workspace_id", flat=True))
        if not workspace_ids:
            return 0
        suspended.update(is_active=True, updated_at=now)
        ProjectMember.objects.filter(member=user, workspace_id__in=workspace_ids, is_active=False).update(
            is_active=True, updated_at=now
        )
        for workspace_id in workspace_ids:
            notify_membership(workspace_id)
    return len(workspace_ids)
