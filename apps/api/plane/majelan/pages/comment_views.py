# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Session routes of a page's inline comment threads"""

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Page, Project
from plane.majelan.github.views import bad_request
from plane.majelan.pages import comments, reviews
from plane.majelan.pages.models import PageComment, PageCommentThread
from plane.majelan.pages.notifications import can_open
from plane.majelan.pages.views import visible_pages

READ = [ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST]
WRITE = [ROLE.ADMIN, ROLE.MEMBER]


def not_found(what: str) -> Response:
    return Response({"error": f"{what} not found"}, status=status.HTTP_404_NOT_FOUND)


def forbidden(error: str) -> Response:
    return Response({"error": error}, status=status.HTTP_403_FORBIDDEN)


class CommentBase(BaseAPIView):
    def page(self, request, slug, project_id, page_id) -> Page | None:
        page = visible_pages(request.user, project_id).filter(pk=page_id, workspace__slug=slug).first()
        project = Project.objects.get(pk=project_id)
        return page if page and can_open(page, project, request.user.id) else None

    def thread(self, page, thread_id) -> PageCommentThread | None:
        return comments.threads_with_comments(PageCommentThread.objects.filter(pk=thread_id, page=page)).first()

    def body(self, request) -> dict:
        return request.data if isinstance(request.data, dict) else {}


class PageThreadsEndpoint(CommentBase):
    @allow_permission(READ)
    def get(self, request, slug, project_id, page_id):
        page = self.page(request, slug, project_id, page_id)
        if page is None:
            return not_found("Page")
        threads = comments.threads_with_comments(PageCommentThread.objects.filter(page=page))
        return Response([comments.serialize_thread(thread) for thread in threads])

    @allow_permission(WRITE)
    def post(self, request, slug, project_id, page_id):
        page = self.page(request, slug, project_id, page_id)
        if page is None:
            return not_found("Page")
        if page.archived_at:
            return bad_request("An archived page is read-only")
        data = self.body(request)
        quote = data.get("quote", "")
        if not isinstance(quote, str):
            return bad_request("quote is a string")
        html, error = comments.clean_comment_html(data.get("comment_html"))
        if error:
            return bad_request(error)
        thread = comments.create_thread(page, project_id, request.user, quote, html)
        return Response(comments.serialize_thread(thread), status=status.HTTP_201_CREATED)


class PageThreadEndpoint(CommentBase):
    @allow_permission(WRITE)
    def patch(self, request, slug, project_id, page_id, thread_id):
        page = self.page(request, slug, project_id, page_id)
        thread = page and self.thread(page, thread_id)
        if not thread:
            return not_found("Thread")
        if page.archived_at:
            return bad_request("An archived page is read-only")
        resolved = self.body(request).get("resolved")
        if not isinstance(resolved, bool):
            return bad_request("resolved is a boolean")
        user = request.user
        if user.id not in (thread.created_by_id, page.owned_by_id) and not comments.is_project_admin(user, project_id):
            return forbidden("Only the thread author, the page owner or a project admin can do this")
        comments.set_resolved(thread, user, resolved)
        if resolved:
            # Resolving the last open thread can complete the approval of a reviewed page.
            result = reviews.recompute(page, project_id, user)
            reviews.queue_review_notifications(page, project_id, user, result.notify)
        return Response(comments.serialize_thread(thread))

    @allow_permission(WRITE)
    def delete(self, request, slug, project_id, page_id, thread_id):
        page = self.page(request, slug, project_id, page_id)
        thread = page and self.thread(page, thread_id)
        if not thread:
            return not_found("Thread")
        if page.archived_at:
            return bad_request("An archived page is read-only")
        if request.user.id != thread.created_by_id and not comments.is_project_admin(request.user, project_id):
            return forbidden("Only the thread author or a project admin can delete it")
        thread.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ThreadCommentsEndpoint(CommentBase):
    @allow_permission(WRITE)
    def post(self, request, slug, project_id, page_id, thread_id):
        page = self.page(request, slug, project_id, page_id)
        thread = page and self.thread(page, thread_id)
        if not thread:
            return not_found("Thread")
        if page.archived_at:
            return bad_request("An archived page is read-only")
        html, error = comments.clean_comment_html(self.body(request).get("comment_html"))
        if error:
            return bad_request(error)
        comment = comments.add_comment(thread, request.user, html, "replied")
        return Response(comments.serialize_comment(comment), status=status.HTTP_201_CREATED)


class ThreadCommentEndpoint(CommentBase):
    def comment(self, request, slug, project_id, page_id, thread_id, comment_id):
        page = self.page(request, slug, project_id, page_id)
        thread = page and self.thread(page, thread_id)
        comment = thread and PageComment.objects.filter(pk=comment_id, thread=thread).first()
        return page, thread, comment

    @allow_permission(WRITE)
    def patch(self, request, slug, project_id, page_id, thread_id, comment_id):
        page, thread, comment = self.comment(request, slug, project_id, page_id, thread_id, comment_id)
        if not comment:
            return not_found("Comment")
        if page.archived_at:
            return bad_request("An archived page is read-only")
        if request.user.id != comment.created_by_id:
            return forbidden("Only the author can edit a comment")
        html, error = comments.clean_comment_html(self.body(request).get("comment_html"))
        if error:
            return bad_request(error)
        return Response(comments.serialize_comment(comments.edit_comment(comment, html)))

    @allow_permission(WRITE)
    def delete(self, request, slug, project_id, page_id, thread_id, comment_id):
        page, thread, comment = self.comment(request, slug, project_id, page_id, thread_id, comment_id)
        if not comment:
            return not_found("Comment")
        if page.archived_at:
            return bad_request("An archived page is read-only")
        if request.user.id != comment.created_by_id and not comments.is_project_admin(request.user, project_id):
            return forbidden("Only the author or a project admin can delete a comment")
        first = thread.comments.all()[0]
        with transaction.atomic():
            if first.id == comment.id:
                thread.delete()
            comment.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
