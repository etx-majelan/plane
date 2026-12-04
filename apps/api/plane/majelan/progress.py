# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db.models import Count, Q

GROUPS = ["backlog", "unstarted", "started", "completed", "cancelled"]


def progress(issues):
    # distinct: callers may pass querysets built through joins (initiatives).
    counts = issues.filter(deleted_at__isnull=True, archived_at__isnull=True, is_draft=False).aggregate(
        total=Count("id", distinct=True),
        **{group: Count("id", distinct=True, filter=Q(state__group=group)) for group in GROUPS},
    )
    not_cancelled = counts["total"] - counts["cancelled"]
    counts["completion"] = round(counts["completed"] / not_cancelled, 4) if not_cancelled else 0.0
    return counts
