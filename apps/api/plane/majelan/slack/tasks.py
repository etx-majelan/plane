# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from celery import shared_task


@shared_task
def process_slack_event(event_pk: str) -> None:
    """Filled in by the event-processing task"""
