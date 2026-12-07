# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from plane.majelan.github.config import get_config
from plane.majelan.github.handlers import HANDLERS
from plane.majelan.github.models import GithubDelivery
from plane.utils.exception_logger import log_exception


@shared_task
def process_github_delivery(delivery_id: str):
    config = get_config()
    if config is None:
        return
    with transaction.atomic():
        # The row lock makes a second copy of the message (SQS) wait, then find the row processed.
        delivery = GithubDelivery.objects.select_for_update().filter(pk=delivery_id, processed_at__isnull=True).first()
        if delivery is None:
            return
        try:
            with transaction.atomic():
                HANDLERS[delivery.event](config, delivery.payload)
        except Exception as e:
            log_exception(e)
            delivery.error = repr(e)
            delivery.save(update_fields=["error", "updated_at"])
            return
        delivery.processed_at = timezone.now()
        delivery.error = ""
        delivery.save(update_fields=["processed_at", "error", "updated_at"])
