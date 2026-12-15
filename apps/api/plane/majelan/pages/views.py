# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Session routes of the web: a page's status, the pages citing a work item, the project's status mapping"""

from types import SimpleNamespace
from uuid import UUID

from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Issue, Page, Project
from plane.majelan.github.keys import find_keys
from plane.majelan.github.views import bad_request, validate_state_mapping
from plane.majelan.pages.automation import (
    STATUSES,
    OpenThreads,
    effective_mapping,
    page_status,
    set_status,
    title_work_items,
)
from plane.majelan.pages import reviews
from plane.majelan.pages.comments import is_project_admin
from plane.majelan.pages.models import PageReviewer, PageStatus, PageStatusSettings
from plane.majelan.workspace_automations import IMPOSED, PAGES, imposed


def visible_pages(user, project_id):
    """The project's pages the user can open: public ones and the user's private ones"""
    return Page.objects.filter(
        Q(access=Page.PUBLIC_ACCESS) | Q(owned_by=user),
        project_pages__project_id=project_id,
        project_pages__deleted_at__isnull=True,
    )


def status_detail(page: Page, user, title: str | None = None) -> dict:
    return {
        "status": page_status(page),
        "work_items": [
            {
                "id": str(issue.id),
                "project_id": str(issue.project_id),
                "sequence_id": issue.sequence_id,
                "name": issue.name,
                "state_id": str(issue.state_id) if issue.state_id else None,
            }
            for issue in title_work_items(page, user, title)
        ],
    }


def open_threads_error(error: OpenThreads) -> Response:
    return Response(
        {"error": "Resolve the page's open discussions first", "open_threads": error.count},
        status=status.HTTP_400_BAD_REQUEST,
    )


def review_error(error: reviews.ReviewError) -> Response:
    code = status.HTTP_403_FORBIDDEN if error.code == "forbidden" else status.HTTP_400_BAD_REQUEST
    return Response({"error": error.message}, status=code)


def reviewers_detail(page: Page, project_id, user, title: str | None = None) -> dict:
    """The status detail plus the page's reviews; reviewers who left the project stay listed, flagged inactive"""
    active = set(reviews.active_reviewers(page, project_id).values_list("reviewer_id", flat=True))
    # review() hashes the title on screen, so compare against it rather than the stored name
    current = reviews.content_hash(
        SimpleNamespace(name=page.name if title is None else title, description_stripped=page.description_stripped)
    )
    marks = PageStatus.objects.filter(page=page).first()
    detail = status_detail(page, user, title)
    return {
        **detail,
        "ready_by": str(marks.ready_by_id) if marks and marks.ready_by_id else None,
        "ready_at": marks.ready_at if marks else None,
        "forced_by": str(marks.forced_by_id) if marks and marks.forced_by_id else None,
        "forced_at": marks.forced_at if marks else None,
        "can_force": is_project_admin(user, project_id),
        # In review with every reviewer approved: an open thread holds the approval
        "held_by_threads": detail["status"] == PageStatus.Status.IN_REVIEW
        and reviews.derived_status(page, project_id) == PageStatus.Status.APPROVED,
        "reviewers": [
            {
                "id": str(row.reviewer_id),
                "display_name": row.reviewer.display_name,
                "avatar_url": row.reviewer.avatar_url,
                "state": row.state,
                "reviewed_at": row.reviewed_at,
                "edited_since_approval": row.state == PageReviewer.State.APPROVED and row.content_hash != current,
                "active": row.reviewer_id in active,
            }
            for row in PageReviewer.objects.filter(page=page).select_related("reviewer").order_by("created_at")
        ],
    }


class PageStatusEndpoint(BaseAPIView):
    def page(self, request, slug, project_id, page_id) -> Page | None:
        return (
            visible_pages(request.user, project_id)
            .filter(pk=page_id, workspace__slug=slug)
            .select_related("workspace")
            .first()
        )

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id, page_id):
        page = self.page(request, slug, project_id, page_id)
        if page is None:
            return Response({"error": "Page not found"}, status=status.HTTP_404_NOT_FOUND)
        # The web sends the title on screen, which Plane saves a few seconds after typing.
        return Response(status_detail(page, request.user, request.query_params.get("title")))

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def patch(self, request, slug, project_id, page_id):
        page = self.page(request, slug, project_id, page_id)
        if page is None:
            return Response({"error": "Page not found"}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        new_status, title = data.get("status"), data.get("title")
        if new_status not in STATUSES:
            return bad_request(f"status is one of {', '.join(STATUSES)}")
        if title is not None and not isinstance(title, str):
            return bad_request("title is a string")
        if page.archived_at:
            return bad_request("An archived page cannot change status")
        locked = reviews.active_reviewers(page, project_id).exists()
        if locked and new_status != PageStatus.Status.DRAFT and not is_project_admin(request.user, project_id):
            return Response(
                {"error": "This page has reviewers: its status follows their reviews"},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            if new_status == PageStatus.Status.DRAFT:
                reviews.back_to_draft(page, project_id, request.user, title)
            elif not locked:
                set_status(page, new_status, request.user, title)
            else:
                reviews.force(page, project_id, request.user, new_status, title)
        except OpenThreads as error:
            return open_threads_error(error)
        except reviews.ReviewError as error:
            return review_error(error)
        return Response(status_detail(page, request.user, title))


REVIEW_ACTIONS = ("ready", "approve", "request_changes", "re_request", "draft", "force_approved", "force_rejected")


class PageReviewBase(BaseAPIView):
    page = PageStatusEndpoint.page

    def run(self, request, slug, project_id, page_id, action):
        """Look the page up, call action(page, title) -> ReviewResult, queue its notifications, answer the detail"""
        page = self.page(request, slug, project_id, page_id)
        if page is None:
            return Response({"error": "Page not found"}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        title = data.get("title")
        if title is not None and not isinstance(title, str):
            return bad_request("title is a string")
        if action is None:
            return Response(reviewers_detail(page, project_id, request.user, request.query_params.get("title")))
        if page.archived_at:
            return bad_request("An archived page cannot change status")
        try:
            result = action(page, title)
        except OpenThreads as error:
            return open_threads_error(error)
        except reviews.ReviewError as error:
            return review_error(error)
        reviews.queue_review_notifications(page, project_id, request.user, result.notify)
        return Response(reviewers_detail(page, project_id, request.user, title))


class PageReviewersEndpoint(PageReviewBase):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id, page_id):
        return self.run(request, slug, project_id, page_id, None)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def post(self, request, slug, project_id, page_id):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            reviewer_id = UUID(str(data.get("reviewer_id")))
        except ValueError:
            return bad_request("reviewer_id is a user id")
        return self.run(
            request,
            slug,
            project_id,
            page_id,
            lambda page, title: reviews.add_reviewer(page, project_id, request.user, reviewer_id, title),
        )


class PageReviewerEndpoint(PageReviewBase):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def delete(self, request, slug, project_id, page_id, user_id):
        return self.run(
            request,
            slug,
            project_id,
            page_id,
            lambda page, title: reviews.remove_reviewer(page, project_id, request.user, user_id, title),
        )


class PageReviewEndpoint(PageReviewBase):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def post(self, request, slug, project_id, page_id):
        data = request.data if isinstance(request.data, dict) else {}
        name = data.get("action")
        if name not in REVIEW_ACTIONS:
            return bad_request(f"action is one of {', '.join(REVIEW_ACTIONS)}")
        user = request.user
        actions = {
            "ready": lambda page, title: reviews.mark_ready(page, project_id, user, title),
            "approve": lambda page, title: reviews.review(page, project_id, user, True, title),
            "request_changes": lambda page, title: reviews.review(page, project_id, user, False, title),
            "re_request": lambda page, title: reviews.re_request(page, project_id, user, title),
            "draft": lambda page, title: reviews.back_to_draft(page, project_id, user, title),
            "force_approved": lambda page, title: reviews.force(
                page, project_id, user, PageStatus.Status.APPROVED, title
            ),
            "force_rejected": lambda page, title: reviews.force(
                page, project_id, user, PageStatus.Status.REJECTED, title
            ),
        }
        return self.run(request, slug, project_id, page_id, actions[name])


class IssuePagesEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id, issue_id):
        issue = Issue.objects.select_related("project").get(pk=issue_id, project_id=project_id, workspace__slug=slug)
        keys = {f"{issue.project.identifier}-{issue.sequence_id}".upper()}
        if issue.external_source == "jira" and issue.external_id:
            keys.add(issue.external_id.upper())
        text_match = Q(pk__in=[])
        for key in keys:
            text_match |= Q(name__icontains=key) | Q(description_html__icontains=key)
        # icontains narrows the search; find_keys drops longer keys (PROJ-123 for PROJ-12). No DISTINCT needed: a page
        # has one live ProjectPage per project.
        cited = []
        for page in visible_pages(request.user, project_id).filter(text_match).only("id", "name", "description_html"):
            drives = bool(keys & set(find_keys(page.name)))
            if drives or keys & set(find_keys(page.description_html)):
                cited.append((page, drives))
        statuses = dict(
            PageStatus.objects.filter(page_id__in=[page.id for page, _ in cited]).values_list("page_id", "status")
        )
        rows = [
            {
                "id": str(page.id),
                "name": page.name,
                "status": statuses.get(page.id, PageStatus.Status.DRAFT),
                "drives": drives,
            }
            for page, drives in cited
        ]
        return Response(sorted(rows, key=lambda page: (not page["drives"], page["name"].lower())))


def page_status_settings(project) -> dict:
    return {"state_mapping": effective_mapping(project), "imposed": imposed(project.workspace_id, PAGES)}


class PageStatusSettingsEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id):
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        return Response(page_status_settings(project))

    @allow_permission([ROLE.ADMIN])
    def patch(self, request, slug, project_id):
        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        mapping = request.data.get("state_mapping") if isinstance(request.data, dict) else None
        if imposed(project.workspace_id, PAGES):
            return bad_request(IMPOSED)
        error = validate_state_mapping(project, mapping, STATUSES, "page statuses")
        if error:
            return bad_request(error)
        PageStatusSettings.objects.update_or_create(project=project, defaults={"state_mapping": mapping})
        return Response(page_status_settings(project))
