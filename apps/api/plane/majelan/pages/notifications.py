# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from uuid import UUID

from celery import shared_task

from plane.app.permissions import ROLE
from plane.bgtasks.notification_task import get_new_comment_mentions
from plane.db.models import Notification, Project, ProjectMember
from plane.majelan.pages.models import PageComment
from plane.majelan.pages.views import visible_pages
from plane.majelan.slack import send_mention_dms


def can_open(page, project, user_id) -> bool:
    """Whether the user may open the page: an active member, a guest only with guest_view_all_features"""
    member = ProjectMember.objects.filter(project=project, member_id=user_id, is_active=True).first()
    if member is None or (member.role == ROLE.GUEST.value and not project.guest_view_all_features):
        return False
    return visible_pages(member.member, project.id).filter(pk=page.pk).exists()


def page_payload(page, project_id) -> dict:
    return {"id": str(page.id), "name": page.name, "project_id": str(project_id)}


def is_uuid(value) -> bool:
    try:
        UUID(str(value))
        return True
    except ValueError:
        return False


def recipients(comment, verb: str, old_html: str | None = None) -> dict:
    """{user_id: reason} for a comment: mentions, then earlier authors on a reply, then the owner on a new thread"""
    thread = comment.thread
    reasons = {m: "mentioned" for m in get_new_comment_mentions(comment.comment_html, old_html) if is_uuid(m)}
    if verb == "replied":
        for author in thread.comments.exclude(pk=comment.pk).values_list("created_by_id", flat=True):
            reasons.setdefault(str(author), "replied")
    elif verb == "created":
        reasons.setdefault(str(thread.page.owned_by_id), "created")
    reasons.pop(str(comment.created_by_id), None)
    project = Project.objects.get(pk=thread.project_id)
    return {uid: r for uid, r in reasons.items() if uid != "None" and can_open(thread.page, project, uid)}


@shared_task
def page_comment_notifications(comment_id: str, verb: str, old_html: str | None = None):
    comment = PageComment.objects.select_related("thread__page").filter(pk=comment_id).first()
    if comment is None:
        return
    thread, page = comment.thread, comment.thread.page
    data = {
        "page": page_payload(page, thread.project_id),
        "page_comment": {"thread_id": str(thread.id), "comment_id": str(comment.id), "quote": thread.quote},
    }
    # No EmailNotificationLog row: the email task treats every log as a work item.
    rows = recipients(comment, verb, old_html)
    Notification.objects.bulk_create(
        [
            Notification(
                workspace_id=thread.workspace_id,
                project_id=thread.project_id,
                sender=f"in_app:page_comments:{reason}",
                triggered_by_id=comment.created_by_id,
                receiver_id=user_id,
                entity_identifier=page.id,
                entity_name="page",
                message_html=comment.comment_html,
                message_stripped=comment.comment_stripped,
                data={**data, "page_comment": {**data["page_comment"], "verb": reason}},
            )
            for user_id, reason in rows.items()
        ]
    )
    send_mention_dms(comment, [uid for uid, reason in rows.items() if reason == "mentioned"])
