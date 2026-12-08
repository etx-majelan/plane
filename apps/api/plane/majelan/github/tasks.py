# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from collections import defaultdict
from datetime import timedelta

from celery import shared_task
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from plane.majelan.github import client
from plane.majelan.github.comment import comment_body
from plane.majelan.github.config import get_config
from plane.majelan.github.deployments import recent_production  # also registers the deployment_status handler
from plane.majelan.github.handlers import HANDLERS
from plane.majelan.github.models import GithubDelivery, GitPullRequest, GitRepository
from plane.utils.exception_logger import log_exception

WATERMARK_KEY = "majelan:github:replay_watermark"
REDELIVERY_WINDOW = timedelta(days=3)  # GitHub redelivers deliveries up to 3 days old
MAX_ATTEMPTS = 3
REQUEUE_AFTER = timedelta(minutes=15)
MAX_REDELIVERIES = 500
DELIVERY_RETENTION = timedelta(days=30)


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


def _take_retry(key: str) -> bool:
    """Counts one retry of key for 3 days; False once MAX_ATTEMPTS - 1 retries were taken"""
    cache.add(key, 0, timeout=int(REDELIVERY_WINDOW.total_seconds()))
    return cache.incr(key) < MAX_ATTEMPTS


def _failed(entries: list[dict]) -> bool:
    """entries: the attempts of one GUID, newest first"""
    latest = entries[0]["status_code"]
    return (
        len(entries) < MAX_ATTEMPTS
        and not any(200 <= e["status_code"] < 300 for e in entries)
        and (latest == 0 or latest >= 500)
    )


@shared_task
def replay_failed_deliveries():
    """Ask GitHub to redeliver what the webhook missed while the database was stopped"""
    config = get_config()
    if config is None:
        return
    started = timezone.now()
    # Stored but never processed: a killed worker, the database stopping mid-task, or a handler error.
    stuck = GithubDelivery.objects.filter(
        processed_at__isnull=True, created_at__lt=started - REQUEUE_AFTER, created_at__gte=started - REDELIVERY_WINDOW
    ).values_list("id", flat=True)
    for delivery_id in stuck:
        if _take_retry(f"majelan:github:requeue:{delivery_id}"):
            process_github_delivery.delay(str(delivery_id))
    cutoff = started - REDELIVERY_WINDOW
    watermark = cache.get(WATERMARK_KEY)
    if watermark is not None:
        cutoff = max(cutoff, watermark - timedelta(hours=1))
    attempts = defaultdict(list)
    for entry in client.paginate("/app/hook/deliveries", config=config, app=True):  # newest first
        if parse_datetime(entry["delivered_at"]) < cutoff:
            break
        attempts[entry["guid"]].append(entry)
    known = set(GithubDelivery.all_objects.filter(guid__in=list(attempts)).values_list("guid", flat=True))
    failed = [(guid, entries[0]["id"]) for guid, entries in attempts.items() if guid not in known and _failed(entries)]
    for guid, delivery_id in failed[:MAX_REDELIVERIES]:
        if not _take_retry(f"majelan:github:redelivery:{guid}"):
            continue
        try:
            client.gh("POST", f"/app/hook/deliveries/{delivery_id}/attempts", config=config, app=True)
        except client.GithubError as e:
            log_exception(e)
    # A capped run keeps the old watermark, so the next run reads the same window again.
    if len(failed) <= MAX_REDELIVERIES:
        cache.set(WATERMARK_KEY, started, timeout=None)


@shared_task
def purge_github_deliveries():
    GithubDelivery.all_objects.filter(created_at__lt=timezone.now() - DELIVERY_RETENTION).delete()


@shared_task
def seed_repository_deployments(repository_id: str):
    """Once per repository: its last production deployment, for the merge rule of repositories that do not deploy"""
    config = get_config()
    if config is None:
        return
    repo = GitRepository.objects.filter(pk=repository_id, deployments_seeded=False).first()
    if repo is None:
        return
    found = recent_production(config, repo)
    with transaction.atomic():
        # A deployment_status event may have set a later date meanwhile.
        repo = GitRepository.objects.select_for_update().get(pk=repository_id)
        if found:
            repo.last_production_deployed_at = max(repo.last_production_deployed_at or found, found)
        repo.deployments_seeded = True
        repo.save(update_fields=["last_production_deployed_at", "deployments_seeded", "updated_at"])
