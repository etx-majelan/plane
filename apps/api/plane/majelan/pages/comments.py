# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from plane.majelan.pages.models import PageCommentThread

# Max length of a thread's quote, enforced on write.
QUOTE_MAX = 500


def open_thread_count(page):
    return PageCommentThread.objects.filter(page=page, resolved_at__isnull=True).count()
