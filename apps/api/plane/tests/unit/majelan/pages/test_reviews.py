# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import threading

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.db.models import Issue, Page, ProjectMember
from plane.majelan.pages.automation import page_status, set_status
from plane.majelan.pages.comments import create_thread, set_resolved
from plane.majelan.pages.models import PageReviewer, PageStatus, PageStatusSettings
from plane.majelan.pages.reviews import (
    ReviewError,
    add_reviewer,
    back_to_draft,
    content_hash,
    derived_status,
    force,
    mark_ready,
    re_request,
    recompute,
    remove_reviewer,
    review,
)
from plane.tests.unit.majelan.pages.test_automation import make_issue, make_page, make_state, state_of
from plane.tests.unit.majelan.pages.test_comment_notifications import make_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(create_user):
    return create_user


@pytest.fixture
def r1(project):
    return make_user(project, "r1")


@pytest.fixture
def r2(project):
    return make_user(project, "r2")


def ready_page(project, owner, *reviewers, name="Plan"):
    page = make_page(name, owner, project)
    for reviewer in reviewers:
        add_reviewer(page, project.id, owner, reviewer.id)
    mark_ready(page, project.id, owner)
    return page


def row(page, user):
    return PageReviewer.objects.get(page=page, reviewer=user)


def status_row(page):
    return PageStatus.objects.get(page=page)


def created_by(issue, user):
    Issue.objects.filter(id=issue.id).update(created_by=user)


def test_no_reviewers_derives_nothing(project, owner):
    assert derived_status(make_page("Plan", owner, project), project.id) is None


def test_add_reviewer_in_draft_does_not_notify(project, owner, r1):
    page = make_page("Plan", owner, project)
    result = add_reviewer(page, project.id, owner, r1.id)
    assert result.notify == []
    assert (result.status, row(page, r1).state) == ("draft", "pending")


def test_mark_ready_notifies_reviewers_and_sets_in_review(project, owner, r1, r2):
    page = make_page("Plan", owner, project)
    add_reviewer(page, project.id, owner, r1.id)
    add_reviewer(page, project.id, owner, r2.id)
    result = mark_ready(page, project.id, owner)
    assert result.status == page_status(page) == "in_review"
    assert status_row(page).ready_by == owner and status_row(page).ready_at
    assert result.notify == [("review_requested", str(r1.id)), ("review_requested", str(r2.id))]


def test_mark_ready_adds_title_item_creator(project, states, owner, r1):
    requester = make_user(project, "requester")
    issue = make_issue(project, states["started"])
    created_by(issue, requester)
    page = make_page(f"MJP-{issue.sequence_id} plan", owner, project)
    add_reviewer(page, project.id, owner, r1.id)
    result = mark_ready(page, project.id, owner)
    assert row(page, requester).state == "pending"
    assert ("review_requested", str(requester.id)) in result.notify


def test_mark_ready_skips_creator_who_is_actor_guest_or_already_reviewer(project, states, owner, r1):
    guest = make_user(project, "guest", role=5)
    for creator in (owner, guest, r1):
        issue = make_issue(project, states["started"])
        created_by(issue, creator)
        page = make_page(f"MJP-{issue.sequence_id} plan", owner, project)
        add_reviewer(page, project.id, owner, r1.id)
        result = mark_ready(page, project.id, owner)
        assert list(PageReviewer.objects.filter(page=page).values_list("reviewer_id", flat=True)) == [r1.id]
        assert result.notify == [("review_requested", str(r1.id))]
    # The creator marking the page ready is not a reviewer of their own page.
    issue = make_issue(project, states["started"])
    created_by(issue, owner)
    page = make_page(f"MJP-{issue.sequence_id} plan", owner, project)
    with pytest.raises(ReviewError) as error:
        mark_ready(page, project.id, owner)
    assert (error.value.code, error.value.message) == ("invalid", "Add a reviewer first")


def test_mark_ready_without_reviewers_refused(project, owner):
    page = make_page("Plan", owner, project)
    with pytest.raises(ReviewError) as error:
        mark_ready(page, project.id, owner)
    assert (error.value.code, error.value.message) == ("invalid", "Add a reviewer first")
    assert page_status(page) == "draft" and not PageStatus.objects.filter(page=page, ready_at__isnull=False).exists()


def test_changes_requested_wins(project, states, owner, r1, r2):
    review_state = make_state(project, "started", states["started"].sequence + 1)
    changes_state = make_state(project, "started", states["started"].sequence + 2)
    PageStatusSettings.objects.create(
        project=project,
        state_mapping={"in_review": str(review_state.id), "changes_requested": str(changes_state.id)},
    )
    issue = make_issue(project, states["started"])
    page = ready_page(project, owner, r1, r2, name=f"MJP-{issue.sequence_id} plan")
    assert state_of(issue) == review_state.id
    review(page, project.id, r1, approve=True)
    result = review(page, project.id, r2, approve=False)
    assert result.status == page_status(page) == "changes_requested"
    assert result.moved == [issue.id] and state_of(issue) == changes_state.id
    assert result.notify == [("changes_requested", str(owner.id))]
    assert re_request(page, project.id, owner).moved == [issue.id]
    assert page_status(page) == "in_review" and state_of(issue) == review_state.id


def test_re_request_keeps_approvals(project, owner, r1, r2):
    page = ready_page(project, owner, r1, r2)
    review(page, project.id, r1, approve=True)
    review(page, project.id, r2, approve=False)
    approved, requested = row(page, r1), row(page, r2)
    result = re_request(page, project.id, owner)
    assert result.status == "in_review"
    assert result.notify == [("review_requested", str(r2.id))]
    assert row(page, r1).state == "approved" and row(page, r1).reviewed_at == approved.reviewed_at
    assert (row(page, r2).state, row(page, r2).reviewed_at) == ("pending", None)
    assert row(page, r2).updated_at > requested.updated_at


def test_all_approved_moves_page_and_items(project, states, owner, r1, r2):
    issue = make_issue(project, states["started"])
    page = ready_page(project, owner, r1, r2, name=f"MJP-{issue.sequence_id} plan")
    assert review(page, project.id, r1, approve=True).notify == [("approved", str(owner.id))]
    result = review(page, project.id, r2, approve=True)
    assert result.status == page_status(page) == "approved"
    assert state_of(issue) == states["completed"].id
    assert result.notify == [("page_approved", str(owner.id))]


def test_approve_with_open_thread_stays_in_review(project, owner, r1):
    page = ready_page(project, owner, r1)
    thread = create_thread(page, project.id, owner, "q", "<p>hi</p>")
    result = review(page, project.id, r1, approve=True)
    assert row(page, r1).state == "approved"
    assert result.status == page_status(page) == "in_review"
    assert result.notify == [("approved", str(owner.id))]
    set_resolved(thread, owner, True)
    assert recompute(page, project.id, owner).status == "approved"


def test_open_thread_after_changes_requested_goes_in_review(project, owner, r1):
    page = ready_page(project, owner, r1)
    create_thread(page, project.id, owner, "q", "<p>hi</p>")
    review(page, project.id, r1, approve=False)
    assert review(page, project.id, r1, approve=True).status == page_status(page) == "in_review"


def test_mark_ready_with_kept_approvals_and_open_thread_goes_in_review(project, owner, r1, r2):
    page = make_page("Plan", owner, project)
    add_reviewer(page, project.id, owner, r1.id)
    PageReviewer.objects.filter(page=page).update(state="approved")
    create_thread(page, project.id, owner, "q", "<p>hi</p>")
    assert mark_ready(page, project.id, owner).status == page_status(page) == "in_review"
    # Only reviewers who have not approved yet are asked.
    back_to_draft(page, project.id, owner)
    add_reviewer(page, project.id, owner, r2.id)
    assert mark_ready(page, project.id, owner).notify == [("review_requested", str(r2.id))]


def test_only_reviewer_can_review(project, owner, r1, r2):
    page = ready_page(project, owner, r1)
    with pytest.raises(ReviewError) as error:
        review(page, project.id, r2, approve=True)
    assert error.value.code == "forbidden"
    ProjectMember.objects.filter(project=project, member=r1).update(is_active=False)
    with pytest.raises(ReviewError) as error:
        review(page, project.id, r1, approve=True)
    assert error.value.code == "forbidden"


def test_no_review_on_approved_or_rejected(project, owner, r1, r2):
    page = ready_page(project, owner, r1, r2)
    for status in ("approved", "rejected"):
        force(page, project.id, owner, status)
        with pytest.raises(ReviewError) as error:
            review(page, project.id, r1, approve=True)
        assert error.value.code == "invalid"
        with pytest.raises(ReviewError) as error:
            re_request(page, project.id, owner)
        assert error.value.code == "invalid"
    draft = make_page("Draft", owner, project)
    add_reviewer(draft, project.id, owner, r1.id)
    with pytest.raises(ReviewError) as error:
        review(draft, project.id, r1, approve=True)
    assert error.value.code == "invalid"


def test_no_reviewer_change_on_approved(project, owner, r1, r2):
    page = ready_page(project, owner, r1)
    review(page, project.id, r1, approve=True)
    assert page_status(page) == "approved"
    for action in (
        lambda: add_reviewer(page, project.id, owner, r2.id),
        lambda: remove_reviewer(page, project.id, owner, r1.id),
    ):
        with pytest.raises(ReviewError) as error:
            action()
        assert error.value.code == "invalid"
    assert list(PageReviewer.objects.filter(page=page).values_list("reviewer_id", flat=True)) == [r1.id]


def test_add_reviewer_refuses_guests_and_inactive(project, owner):
    page = make_page("Plan", owner, project)
    for user in (make_user(project, "guest", role=5), make_user(project, "gone", active=False)):
        with pytest.raises(ReviewError) as error:
            add_reviewer(page, project.id, owner, user.id)
        assert error.value.code == "invalid"
    assert not PageReviewer.objects.filter(page=page).exists()


def test_remove_last_pending_reviewer_approves(project, states, owner, r1, r2):
    issue = make_issue(project, states["started"])
    page = ready_page(project, owner, r1, r2, name=f"MJP-{issue.sequence_id} plan")
    review(page, project.id, r1, approve=True)
    result = remove_reviewer(page, project.id, owner, r2.id)
    assert result.status == "approved" and result.moved == [issue.id]
    assert not PageReviewer.objects.filter(page=page, reviewer=r2).exists()
    assert PageReviewer.all_objects.filter(page=page, reviewer=r2, deleted_at__isnull=False).exists()


def test_back_to_draft_from_approved_clears_ready_and_force(project, owner, r1):
    page = ready_page(project, owner, r1)
    force(page, project.id, owner, "approved")
    result = back_to_draft(page, project.id, owner)
    assert result.status == page_status(page) == "draft"
    stored = status_row(page)
    assert (stored.ready_by, stored.ready_at, stored.forced_by, stored.forced_at) == (None, None, None, None)
    assert row(page, r1).state == "pending"


def test_force_requires_admin_and_is_recorded(project, states, owner, r1):
    issue = make_issue(project, states["started"])
    page = ready_page(project, owner, r1, name=f"MJP-{issue.sequence_id} plan")
    with pytest.raises(ReviewError) as error:
        force(page, project.id, r1, "approved")
    assert error.value.code == "forbidden"
    with pytest.raises(ReviewError) as error:
        force(page, project.id, owner, "in_review")
    assert error.value.code == "invalid"
    result = force(page, project.id, owner, "rejected")
    assert result.status == page_status(page) == "rejected" and result.moved == [issue.id]
    assert status_row(page).forced_by == owner and status_row(page).forced_at
    # Forcing the status a page already has records nothing.
    plain = ready_page(project, owner, r1)
    set_status(plain, "rejected", owner)
    assert force(plain, project.id, owner, "rejected").moved == []
    assert (status_row(plain).forced_by, status_row(plain).forced_at) == (None, None)


def test_mark_ready_adds_creators_of_two_title_keys(project, states, owner, r1):
    ann, bob = make_user(project, "ann"), make_user(project, "bob")
    first, second = make_issue(project, states["started"]), make_issue(project, states["started"])
    created_by(first, ann)
    created_by(second, bob)
    page = make_page(f"MJP-{first.sequence_id} MJP-{second.sequence_id} plan", owner, project)
    add_reviewer(page, project.id, owner, r1.id)
    result = mark_ready(page, project.id, owner)
    assert {user_id for _, user_id in result.notify} == {str(r1.id), str(ann.id), str(bob.id)}
    assert set(PageReviewer.objects.filter(page=page).values_list("reviewer_id", flat=True)) == {r1.id, ann.id, bob.id}


def test_mark_ready_skips_inactive_creator(project, states, owner, r1):
    gone = make_user(project, "gone", active=False)
    issue = make_issue(project, states["started"])
    created_by(issue, gone)
    page = make_page(f"MJP-{issue.sequence_id} plan", owner, project)
    add_reviewer(page, project.id, owner, r1.id)
    assert mark_ready(page, project.id, owner).notify == [("review_requested", str(r1.id))]
    assert not PageReviewer.objects.filter(page=page, reviewer=gone).exists()


def test_back_move_from_changes_requested_to_draft(project, states, owner, r1):
    review_state = make_state(project, "started", states["started"].sequence + 1)
    PageStatusSettings.objects.create(project=project, state_mapping={"in_review": str(review_state.id)})
    issue = make_issue(project, states["started"])
    page = ready_page(project, owner, r1, name=f"MJP-{issue.sequence_id} plan")
    review(page, project.id, r1, approve=False)
    assert page_status(page) == "changes_requested" and state_of(issue) == review_state.id
    assert back_to_draft(page, project.id, owner).moved == [issue.id]
    assert state_of(issue) == states["started"].id


def test_recompute_keeps_final_status(project, owner, r1):
    page = ready_page(project, owner, r1)
    review(page, project.id, r1, approve=True)
    back_to_draft(page, project.id, owner)
    assert mark_ready(page, project.id, owner).notify == []
    assert page_status(page) == "approved"
    set_status(page, "rejected", owner)
    assert recompute(page, project.id, owner).status == page_status(page) == "rejected"


def test_inactive_reviewer_ignored(project, owner, r1, r2):
    page = ready_page(project, owner, r1, r2)
    review(page, project.id, r2, approve=True)
    ProjectMember.objects.filter(project=project, member=r1).update(is_active=False)
    result = recompute(page, project.id, r2)
    assert result.status == page_status(page) == "approved"
    assert result.notify == [("page_approved", str(owner.id))]


def test_first_reviewer_on_page_already_in_review(project, owner, r1):
    adder = make_user(project, "adder")
    page = make_page("Plan", owner, project)
    set_status(page, "in_review", owner)
    result = add_reviewer(page, project.id, adder, r1.id)
    assert result.status == "in_review"
    assert status_row(page).ready_by == adder and status_row(page).ready_at
    assert result.notify == [("review_requested", str(r1.id))]


def test_edited_since_approval_hash(project, owner, r1):
    page = ready_page(project, owner, r1)
    review(page, project.id, r1, approve=True)
    page.refresh_from_db()
    assert row(page, r1).content_hash == content_hash(page)
    before = content_hash(page)
    page.is_locked = True
    assert content_hash(page) == before
    page.description_stripped = "edited"
    assert content_hash(page) != before


def test_last_approvals_lock_before_reading_reviews(project, states, owner, r1, r2):
    issue = make_issue(project, states["started"])
    page = ready_page(project, owner, r1, r2, name=f"MJP-{issue.sequence_id} plan")
    first = review(Page.objects.get(pk=page.pk), project.id, r1, approve=True)
    with CaptureQueriesContext(connection) as queries:
        second = review(Page.objects.get(pk=page.pk), project.id, r2, approve=True)
    third = recompute(Page.objects.get(pk=page.pk), project.id, r2)
    assert [bool(result.moved) for result in (first, second, third)] == [False, True, False]
    sql = [query["sql"] for query in queries.captured_queries]
    lock = next(i for i, q in enumerate(sql) if "FOR UPDATE" in q and '"pages"' in q)
    assert lock < next(i for i, q in enumerate(sql) if "majelan_page_reviewers" in q)


@pytest.mark.django_db(transaction=True)
def test_concurrent_last_approvals_move_once(project, states, owner, r1, r2):
    issue = make_issue(project, states["started"])
    page = ready_page(project, owner, r1, r2, name=f"MJP-{issue.sequence_id} plan")
    barrier, results, errors = threading.Barrier(2), [], []

    def approve(reviewer):
        try:
            barrier.wait()
            results.append(review(Page.objects.get(pk=page.pk), project.id, reviewer, approve=True))
        except Exception as error:  # noqa: BLE001
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=approve, args=(reviewer,)) for reviewer in (r1, r2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(len(result.moved) for result in results) == [0, 1]
    assert page_status(page) == "approved" and state_of(issue) == states["completed"].id


def test_private_page_accepts_only_its_owner_as_reviewer(project, owner, r1):
    page = make_page("Plan", owner, project)
    Page.objects.filter(pk=page.pk).update(access=Page.PRIVATE_ACCESS)
    with pytest.raises(ReviewError) as error:
        add_reviewer(page, project.id, owner, r1.id)
    assert error.value.code == "invalid" and not PageReviewer.objects.filter(page=page).exists()
    add_reviewer(page, project.id, r1, owner.id)
    assert PageReviewer.objects.filter(page=page, reviewer=owner).exists()


def test_mark_ready_skips_private_requester(project, states, owner, r1, r2):
    issue = make_issue(project, states["started"])
    created_by(issue, r2)
    page = make_page("Plan", owner, project)
    add_reviewer(page, project.id, owner, r1.id)
    Page.objects.filter(pk=page.pk).update(access=Page.PRIVATE_ACCESS, name=f"MJP-{issue.sequence_id} plan")
    page.refresh_from_db()
    mark_ready(page, project.id, owner)
    assert not PageReviewer.objects.filter(page=page, reviewer=r2).exists()


def test_removing_changes_requested_needs_the_reviewer_or_an_admin(project, owner, r1, r2):
    other = make_user(project, "other")
    page = ready_page(project, owner, r1, r2)
    review(page, project.id, r1, approve=False)
    with pytest.raises(ReviewError) as error:
        remove_reviewer(page, project.id, other, r1.id)
    assert error.value.code == "forbidden" and PageReviewer.objects.filter(page=page, reviewer=r1).exists()
    remove_reviewer(page, project.id, r1, r1.id)
    assert not PageReviewer.objects.filter(page=page, reviewer=r1).exists()
    review(page, project.id, r2, approve=False)
    # owner is the project admin of the fixture
    remove_reviewer(page, project.id, owner, r2.id)
    assert not PageReviewer.objects.filter(page=page, reviewer=r2).exists()


def test_re_request_moves_work_items_back_from_changes_requested(project, states, owner, r1):
    review_state = make_state(project, "started", states["started"].sequence + 1)
    changes_state = make_state(project, "started", states["started"].sequence + 2)
    PageStatusSettings.objects.create(
        project=project,
        state_mapping={"in_review": str(review_state.id), "changes_requested": str(changes_state.id)},
    )
    issue = make_issue(project, states["started"])
    page = ready_page(project, owner, r1, name=f"MJP-{issue.sequence_id} plan")
    review(page, project.id, r1, approve=False)
    assert state_of(issue) == changes_state.id
    assert re_request(page, project.id, owner).moved == [issue.id]
    assert state_of(issue) == review_state.id
