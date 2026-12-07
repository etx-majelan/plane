# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from plane.majelan.github import client
from plane.majelan.github.comment import comment_body
from plane.majelan.github.config import get_config
from plane.majelan.github.handlers import HANDLERS
from plane.majelan.github.models import GithubDelivery, GitPullRequest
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


@shared_task
def sync_bot_comment(pull_request_id: str):
    config = get_config()
    if config is None:
        return
    with transaction.atomic():
        # The lock keeps two copies of the task from posting two comments.
        pr = GitPullRequest.objects.select_for_update().select_related("repository").filter(pk=pull_request_id).first()
        # A comment on a public repository would publish work item titles.
        if pr is None or not pr.repository.private:
            return
        body = comment_body(pr)
        if body is None:
            return
        comments = f"/repos/{pr.repository.full_name}/issues"
        if pr.bot_comment_id:
            try:
                client.gh("PATCH", f"{comments}/comments/{pr.bot_comment_id}", config=config, json={"body": body})
                return
            except client.GithubError as e:
                if e.status != 404:
                    raise
        response = client.gh("POST", f"{comments}/{pr.number}/comments", config=config, json={"body": body})
        pr.bot_comment_id = response.json()["id"]
        pr.save(update_fields=["bot_comment_id", "updated_at"])
