# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""In-app notifications for page review events (requested, approved, changes requested, page approved)"""

from celery import shared_task
from django.db import transaction

from plane.db.models import Notification, Page, Project


def queue_review_notifications(page, project_id, actor, notify) -> None:
    """Queue the task once the transaction commits; nothing to do when notify is empty"""
    if not notify:
        return
    pairs = [[verb, str(user_id)] for verb, user_id in notify]
    transaction.on_commit(lambda: page_review_notifications.delay(str(page.id), str(project_id), str(actor.id), pairs))


@shared_task
def page_review_notifications(page_id: str, project_id: str, actor_id: str, notify: list[list[str]]):
    # Imported here: notifications imports views, which imports reviews, which imports this module.
    from plane.majelan.pages.notifications import can_open, page_payload

    page = Page.objects.filter(pk=page_id).first()
    project = Project.objects.filter(pk=project_id).first()
    if page is None or project is None:
        return
    # No EmailNotificationLog row: the email task treats every log as a work item.
    Notification.objects.bulk_create(
        [
            Notification(
                workspace_id=page.workspace_id,
                project_id=project.id,
                sender=f"in_app:page_reviews:{verb}",
                triggered_by_id=actor_id,
                receiver_id=user_id,
                entity_identifier=page.id,
                entity_name="page",
                data={"page": page_payload(page, project.id), "page_review": {"verb": verb}},
            )
            for verb, user_id in notify
            if user_id != actor_id and can_open(page, project, user_id)
        ]
    )
