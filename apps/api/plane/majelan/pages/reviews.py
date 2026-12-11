# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""PR-style reviews of a page: each action saves the reviews, then the page status follows them through set_status"""

import hashlib
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from plane.app.permissions import ROLE
from plane.db.models import Page, ProjectMember
from plane.majelan.pages.automation import OpenThreads, page_status, set_status, title_work_items
from plane.majelan.pages.comments import is_project_admin
from plane.majelan.pages.models import PageReviewer, PageStatus
from plane.majelan.pages.review_notifications import queue_review_notifications  # noqa: F401 (re-exported)

Status = PageStatus.Status
# Approved and Rejected are final for reviews: only back to Draft leaves them.
FINAL = (Status.APPROVED, Status.REJECTED)
REVIEWABLE = (Status.IN_REVIEW, Status.CHANGES_REQUESTED)


@dataclass
class ReviewResult:
    status: str
    moved: list = field(default_factory=list)
    # (verb, user id) pairs for the caller to queue
    notify: list[tuple[str, str]] = field(default_factory=list)


class ReviewError(Exception):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.message, self.code = message, code


def content_hash(page) -> str:
    return hashlib.sha256(f"{page.name}\n{page.description_stripped or ''}".encode()).hexdigest()


def _members(project_id):
    return ProjectMember.objects.filter(
        project_id=project_id, is_active=True, role__gte=ROLE.MEMBER.value, member__is_active=True
    ).values("member_id")


def active_reviewers(page, project_id):
    """The page's reviewers who are still active members or admins of the project"""
    return PageReviewer.objects.filter(page=page, reviewer_id__in=_members(project_id)).order_by("created_at")


def derived_status(page, project_id) -> str | None:
    states = set(active_reviewers(page, project_id).values_list("state", flat=True))
    if not states:
        return None
    if not PageStatus.objects.filter(page=page, ready_at__isnull=False).exists():
        return Status.DRAFT
    if PageReviewer.State.CHANGES_REQUESTED in states:
        return Status.CHANGES_REQUESTED
    return Status.APPROVED if states == {PageReviewer.State.APPROVED} else Status.IN_REVIEW


def _lock(page) -> Page:
    # The row lock set_status takes, held before any read so that concurrent actions apply one after the other.
    return (
        Page.objects.select_for_update()
        .only("id", "name", "description_stripped", "owned_by", "access")
        .get(pk=page.pk)
    )


def _can_review(locked, user_id) -> bool:
    """A private page is reviewed only by its owner: other reviewers could not open it"""
    return locked.access == Page.PUBLIC_ACCESS or str(user_id) == str(locked.owned_by_id)


def _ids(user_ids, actor) -> list[str]:
    """Distinct ids in order, without the actor"""
    ids = [str(user_id) for user_id in user_ids if user_id]
    return [user_id for i, user_id in enumerate(ids) if user_id != str(actor.id) and user_id not in ids[:i]]


def _authors(locked, actor) -> list[str]:
    ready_by = PageStatus.objects.filter(page=locked).values_list("ready_by_id", flat=True).first()
    return _ids([locked.owned_by_id, ready_by], actor)


def _set_ready(page, actor):
    PageStatus.objects.update_or_create(page=page, defaults={"ready_by": actor, "ready_at": timezone.now()})


def _not_final(page) -> str:
    current = page_status(page)
    if current in FINAL:
        raise ReviewError("Send the page back to Draft first", "invalid")
    return current


def _with(result: ReviewResult, notify: list) -> ReviewResult:
    return ReviewResult(result.status, result.moved, notify + result.notify)


def recompute(page, project_id, actor, title=None) -> ReviewResult:
    """Apply the status the reviews give, as actor; a page without active reviewers keeps its status"""
    with transaction.atomic():
        locked = _lock(page)
        current, derived = page_status(page), derived_status(page, project_id)
        if derived is None or derived == current or current in FINAL:
            return ReviewResult(current)
        try:
            moved = set_status(page, derived, actor, title)
        except OpenThreads:
            # All approved but a thread is open: the page waits In review.
            derived, moved = Status.IN_REVIEW, set_status(page, Status.IN_REVIEW, actor, title)
        authors = _authors(locked, actor) if derived == Status.APPROVED else []
        return ReviewResult(derived, moved, [("page_approved", user_id) for user_id in authors])


def add_reviewer(page, project_id, actor, reviewer_id, title=None) -> ReviewResult:
    with transaction.atomic():
        locked = _lock(page)
        current = _not_final(page)
        if not _members(project_id).filter(member_id=reviewer_id).exists():
            raise ReviewError("Reviewers are active members or admins of the project", "invalid")
        if not _can_review(locked, reviewer_id):
            raise ReviewError("A private page can only be reviewed by its owner", "invalid")
        if PageReviewer.objects.filter(page=page, reviewer_id=reviewer_id).exists():
            return ReviewResult(current)
        PageReviewer(page=page, reviewer_id=reviewer_id).save(created_by_id=actor.id)
        notify = []
        if current in REVIEWABLE:
            # A page put in review from the menu, before it had reviewers, counts as made ready by the adder.
            if not PageStatus.objects.filter(page=page, ready_at__isnull=False).exists():
                _set_ready(page, actor)
            notify = [("review_requested", user_id) for user_id in _ids([reviewer_id], actor)]
        return _with(recompute(page, project_id, actor, title), notify)


def remove_reviewer(page, project_id, actor, reviewer_id, title=None) -> ReviewResult:
    with transaction.atomic():
        _lock(page)
        _not_final(page)
        rows = PageReviewer.objects.filter(page=page, reviewer_id=reviewer_id)
        # Only the reviewer or an admin can drop a veto
        if (
            rows.filter(state=PageReviewer.State.CHANGES_REQUESTED).exists()
            and str(actor.id) != str(reviewer_id)
            and not is_project_admin(actor, project_id)
        ):
            raise ReviewError("Only the reviewer or a project admin can remove requested changes", "forbidden")
        rows.delete()
        return recompute(page, project_id, actor, title)


def mark_ready(page, project_id, actor, title=None) -> ReviewResult:
    with transaction.atomic():
        locked = _lock(page)
        if page_status(page) != Status.DRAFT:
            raise ReviewError("Only a draft can be marked ready for review", "invalid")
        existing = set(PageReviewer.objects.filter(page=page).values_list("reviewer_id", flat=True))
        members = set(_members(project_id).values_list("member_id", flat=True))
        for issue in title_work_items(page, actor, locked.name if title is None else title):
            creator = issue.created_by_id
            wanted = creator != actor.id and creator in members and creator not in existing
            if wanted and _can_review(locked, creator):
                PageReviewer(page=page, reviewer_id=creator).save(created_by_id=actor.id)
                existing.add(creator)
        reviewers = active_reviewers(page, project_id)
        if not reviewers.exists():
            raise ReviewError("Add a reviewer first", "invalid")
        # Approvals kept from before back to Draft stand: only the others are asked to review.
        to_ask = list(reviewers.exclude(state=PageReviewer.State.APPROVED).values_list("reviewer_id", flat=True))
        _set_ready(page, actor)
        notify = [("review_requested", user_id) for user_id in _ids(to_ask, actor)]
        return _with(recompute(page, project_id, actor, title), notify)


def review(page, project_id, actor, approve: bool, title=None) -> ReviewResult:
    with transaction.atomic():
        locked = _lock(page)
        row = active_reviewers(page, project_id).filter(reviewer=actor).first()
        if row is None:
            raise ReviewError("Only a reviewer of the page can review it", "forbidden")
        if page_status(page) not in REVIEWABLE:
            raise ReviewError("The page is not in review", "invalid")
        if title is not None:
            locked.name = title
        row.state = PageReviewer.State.APPROVED if approve else PageReviewer.State.CHANGES_REQUESTED
        row.reviewed_at, row.content_hash = timezone.now(), content_hash(locked) if approve else ""
        row.save()
        result = recompute(page, project_id, actor, title)
        if result.status == Status.APPROVED:
            return result
        verb = "approved" if approve else "changes_requested"
        return _with(result, [(verb, user_id) for user_id in _authors(locked, actor)])


def re_request(page, project_id, actor, title=None) -> ReviewResult:
    """Reviewers who requested changes are pending again; approvals stay"""
    with transaction.atomic():
        _lock(page)
        if page_status(page) != Status.CHANGES_REQUESTED:
            raise ReviewError("Only a page with changes requested can be re-requested", "invalid")
        rows = active_reviewers(page, project_id).filter(state=PageReviewer.State.CHANGES_REQUESTED)
        reset = list(rows.values_list("reviewer_id", flat=True))
        rows.update(state=PageReviewer.State.PENDING, reviewed_at=None, content_hash="", updated_at=timezone.now())
        notify = [("review_requested", user_id) for user_id in _ids(reset, actor)]
        return _with(recompute(page, project_id, actor, title), notify)


def back_to_draft(page, project_id, actor, title=None) -> ReviewResult:
    """Clears the ready mark and any force; the reviews stay"""
    with transaction.atomic():
        _lock(page)
        moved = set_status(page, Status.DRAFT, actor, title)
        PageStatus.objects.filter(page=page).update(ready_by=None, ready_at=None, forced_by=None, forced_at=None)
        return ReviewResult(Status.DRAFT, moved)


def force(page, project_id, actor, status, title=None) -> ReviewResult:
    """An admin sets Approved (still blocked by open threads) or Rejected over the reviews, recorded as forced"""
    with transaction.atomic():
        _lock(page)
        if not is_project_admin(actor, project_id):
            raise ReviewError("Only a project admin can force the status", "forbidden")
        if status not in FINAL:
            raise ReviewError("Only Approved or Rejected can be forced", "invalid")
        if page_status(page) == status:
            return ReviewResult(status)
        moved = set_status(page, status, actor, title)
        PageStatus.objects.filter(page=page).update(forced_by=actor, forced_at=timezone.now())
        return ReviewResult(status, moved)
