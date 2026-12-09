# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from bs4 import BeautifulSoup
from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone

from plane.app.permissions import ROLE
from plane.db.models import Page, ProjectMember
from plane.majelan.pages.models import PageComment, PageCommentThread
from plane.utils.content_validator import validate_html_content
from plane.utils.html_processor import strip_tags

# Max length of a thread's quote; create_thread truncates longer quotes.
QUOTE_MAX = 500


def queue_comment_notifications(comment_id: str, verb: str, old_html: str | None):
    # Imported here: notifications imports views, which imports this module.
    from plane.majelan.pages.notifications import page_comment_notifications

    page_comment_notifications.delay(comment_id, verb, old_html)


def open_thread_count(page):
    return PageCommentThread.objects.filter(page=page, resolved_at__isnull=True).count()


def strip_comment_marks(html: str | None) -> str:
    """The page HTML without its comment marks, so a save that only adds or removes one is not a content change"""
    soup = BeautifulSoup(html or "", "html.parser")
    for span in soup.select("span[data-comment-thread-id]"):
        span.unwrap()
    return str(soup)


def clean_comment_html(value) -> tuple[str | None, str | None]:
    """The sanitized comment and its plain text, or (None, error) when the value is not a non-empty comment"""
    if not isinstance(value, str):
        return None, "comment_html is a string"
    ok, error, clean = validate_html_content(value)
    if not ok:
        return None, error
    # A comment made only of a mention has no text but is not empty
    if not clean or not (strip_tags(clean).strip() or BeautifulSoup(clean, "html.parser").find("mention-component")):
        return None, "comment_html cannot be empty"
    return clean, None


def is_project_admin(user, project_id) -> bool:
    return ProjectMember.objects.filter(
        project_id=project_id, member=user, role=ROLE.ADMIN.value, is_active=True
    ).exists()


def add_comment(thread, user, html: str, verb: str) -> PageComment:
    comment = PageComment(thread=thread, comment_html=html, comment_stripped=strip_tags(html))
    comment.save(created_by_id=user.id)
    transaction.on_commit(lambda: queue_comment_notifications(str(comment.id), verb, None))
    return comment


@transaction.atomic
def create_thread(page, project_id, user, quote: str, html: str) -> PageCommentThread:
    # Same row lock as set_status, so an Approve counting open threads cannot race a new one.
    Page.objects.select_for_update().get(pk=page.pk)
    thread = PageCommentThread(
        page=page, project_id=project_id, workspace_id=page.workspace_id, quote=quote[:QUOTE_MAX]
    )
    thread.save(created_by_id=user.id)
    add_comment(thread, user, html, "created")
    return thread


def edit_comment(comment, html: str) -> PageComment:
    old_html = comment.comment_html
    comment.comment_html, comment.comment_stripped, comment.edited_at = html, strip_tags(html), timezone.now()
    comment.save()
    transaction.on_commit(lambda: queue_comment_notifications(str(comment.id), "edited", old_html))
    return comment


def set_resolved(thread, user, resolved: bool):
    thread.resolved_at, thread.resolved_by = (timezone.now(), user) if resolved else (None, None)
    thread.save()


def serialize_comment(comment) -> dict:
    return {
        "id": str(comment.id),
        "comment_html": comment.comment_html,
        "created_by": str(comment.created_by_id) if comment.created_by_id else None,
        "created_at": comment.created_at,
        "edited_at": comment.edited_at,
    }


def serialize_thread(thread) -> dict:
    return {
        "id": str(thread.id),
        "quote": thread.quote,
        "created_by": str(thread.created_by_id) if thread.created_by_id else None,
        "created_at": thread.created_at,
        "resolved_at": thread.resolved_at,
        "resolved_by": str(thread.resolved_by_id) if thread.resolved_by_id else None,
        "comments": [serialize_comment(c) for c in thread.comments.all()],
    }


def threads_with_comments(queryset):
    """Threads with their live comments in creation order, in two queries"""
    return queryset.order_by("created_at").prefetch_related(
        Prefetch("comments", queryset=PageComment.objects.order_by("created_at"))
    )
