# Page Reviewers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PR-style reviewers on Plane pages: each named reviewer approves or requests changes, the page header lists their reviews, and the page status is derived from them.

**Architecture:** A `PageReviewer` row per reviewer holds the current review. A new module `plane/majelan/pages/reviews.py` holds every review action and one `recompute` that applies the derived status through the existing `set_status` (row lock, open-threads gate, work item moves). Session endpoints serve the web header; a Celery task writes in-app notifications like page comments do.

**Tech Stack:** Django 5.2 / DRF (apps/api), Next.js + MobX + SWR (apps/web), pytest in `docker-compose-test.yml`.

**Spec:** `docs/superpowers/specs/2026-12-11-page-reviewers-design.md`

## Global Constraints

- Statuses: `draft`, `in_review`, `changes_requested`, `approved`, `rejected`; review states: `pending`, `approved`, `changes_requested`.
- Reviewers and actors: active project members or admins (role >= 15), never guests; membership checked on the URL project.
- Approved and Rejected are final for reviews: no review, reviewer change or re-request; the only way out is back to Draft (clears `ready_*` and `forced_*`, keeps reviews).
- Pages without reviewers keep today's manual menu unchanged.
- Every status change goes through `set_status`; the actor is the user whose action caused it.
- Migration `majelan/0005_page_reviewers` is applied only with the user's explicit go.
- English for code, comments, docs; fork files carry the 3-line majelanX copyright/SPDX header.
- i18n keys in `en` and `fr` only (`packages/i18n/src/locales/{en,fr}/page.json`, `project-settings.json`).
- Run the API tests with: `docker compose -f docker-compose-test.yml run --rm --build api-tests pytest plane/tests/unit/majelan plane/tests/contract/api/majelan plane/tests/contract/api/test_majelan_work_item_subscribers.py plane/tests/contract/app/majelan` (from the container: see memory `plane-api-tests-and-commits-from-container`).

## Review Focus

1. Two reviewers approving at the same moment: the last approval must make the page Approved exactly once (row lock in `set_status`; `recompute` reads reviews after taking it). Test in Task 2.
2. A reviewer removed from the project (inactive membership) while pending: the page must not stay In review forever; inactive reviewers are ignored by `recompute`. Test in Task 2.
3. The title's work item creator is the page's only reviewer and is also the person who marks it ready: refused with "add a reviewer first", not an empty review. Test in Task 2.
4. Approve while an open thread exists, then the thread is resolved by someone who is not a reviewer: the page becomes Approved with the resolver as actor. Test in Task 3.
5. A non-admin PATCHing the status of a page with reviewers to Approved: 403, status unchanged. Test in Task 4.

---

### Task 1: Schema, new status and mapping

**Files:**
- Modify: `apps/api/plane/majelan/pages/models.py`
- Create: `apps/api/plane/majelan/migrations/0005_page_reviewers.py` (via `makemigrations majelan`, then add the fork header)
- Modify: `apps/api/plane/majelan/pages/automation.py` (`default_mapping`)
- Modify: `packages/types/src/majelan/page-status.ts`, `apps/web/components/majelan/pages/status-control.tsx` (`PAGE_STATUSES`, `STATUS_VARIANT`), `packages/i18n/src/locales/{en,fr}/page.json` and `project-settings.json` (label + hint for `changes_requested`)
- Test: `apps/api/plane/tests/unit/majelan/pages/test_automation.py`

**Interfaces:**
- Produces: `PageStatus.Status.CHANGES_REQUESTED = "changes_requested"`; `PageStatus.ready_by` (FK `db.User`, null, `related_name="majelan_pages_ready"`), `ready_at` (DateTime null), `forced_by` (FK `db.User`, null, `related_name="majelan_pages_forced"`), `forced_at`; model `PageReviewer(page FK db.Page related_name="majelan_reviewers", reviewer FK db.User related_name="majelan_page_reviews", state CharField(24) choices State{PENDING,APPROVED,CHANGES_REQUESTED} default pending, reviewed_at DateTime null, content_hash CharField(64) blank default "")`, `db_table="majelan_page_reviewers"`, `UniqueConstraint(fields=["page","reviewer"], condition=Q(deleted_at__isnull=True), name="majelan_page_reviewer_unique")`.
- `STATUSES` order becomes `draft, in_review, changes_requested, approved, rejected` (declare the choice in that order).

- [ ] **Step 1: Write the failing test** `test_default_mapping_has_changes_requested`: `default_mapping(project)["changes_requested"] is None` and `list(STATUSES) == ["draft","in_review","changes_requested","approved","rejected"]`.
- [ ] **Step 2: Run it**, expect FAIL (KeyError).
- [ ] **Step 3: Implement** the model fields, `PageReviewer`, the mapping entry; generate 0005 (depends on `('majelan','0004_page_comments')`); TS type `TPageStatus` gains `"changes_requested"`, `STATUS_VARIANT.changes_requested = "danger"`, `rejected` keeps `danger`; i18n `page_status.changes_requested` = "Changes requested" / "Modifications demandées" and its settings hint.
- [ ] **Step 4: Run the test suite**, expect PASS (the settings endpoint test that lists statuses may need the new key; update its expected dict).
- [ ] **Step 5: Commit** `feat(pages): add page reviewers schema and changes requested status`.

### Task 2: Review actions and derived status

**Files:**
- Create: `apps/api/plane/majelan/pages/reviews.py`
- Modify: `apps/api/plane/majelan/pages/automation.py` (`set_status` back moves)
- Test: `apps/api/plane/tests/unit/majelan/pages/test_reviews.py` (reuse `make_page`, `make_issue`, `state_of` from `test_automation.py` by importing them, and `make_user` from `test_comment_notifications.py`)

**Interfaces:**
- Consumes: Task 1 models; `set_status(page, status, actor, title=None) -> list`, `OpenThreads`, `title_work_items(page, user, title)`.
- Produces (all in `reviews.py`, each returns `ReviewResult(status: str, moved: list, notify: list[tuple[str, str]])` where `notify` is `(verb, user_id)` pairs; raises `ReviewError(message, code)` with `code` in `{"forbidden","invalid"}`):
  - `content_hash(page) -> str` — sha256 hex of `name + "\n" + description_stripped`.
  - `active_reviewers(page, project_id) -> QuerySet[PageReviewer]` — non-deleted rows whose reviewer is an active member/admin of the project.
  - `derived_status(page, project_id) -> str | None` — None when the page has no active reviewers; else the spec's table (Draft when `ready_at` null; changes_requested if any; approved if all; else in_review).
  - `add_reviewer(page, project_id, actor, reviewer_id, title=None)`, `remove_reviewer(page, project_id, actor, reviewer_id, title=None)`
  - `mark_ready(page, project_id, actor, title=None)`, `review(page, project_id, actor, approve: bool, title=None)`, `re_request(page, project_id, actor, title=None)`, `back_to_draft(page, project_id, actor, title=None)`, `force(page, project_id, actor, status, title=None)` (status in approved/rejected, admin role 20 only)
  - `recompute(page, project_id, actor, title=None) -> ReviewResult` — computes `derived_status`; if not None and different, calls `set_status`; on `OpenThreads` returns the current status unchanged (the review stays saved). Clears `forced_*` when it changes the status.
- `set_status` gains `back_from` entries: `{"in_review": "changes_requested"}` when old is changes_requested, `{"draft": "in_review"}` when old is in_review or changes_requested.

Rules the tests pin (one test each, names as given):
- [ ] **Step 1: Write the failing tests**
  - `test_no_reviewers_derives_nothing`: `derived_status` is None.
  - `test_add_reviewer_in_draft_does_not_notify`: notify == [].
  - `test_mark_ready_notifies_reviewers_and_sets_in_review`: status in_review, `ready_by == actor`, notify == [("review_requested", r1), ("review_requested", r2)].
  - `test_mark_ready_adds_title_item_creator`: page named "PROJ-1 plan", issue created by `requester` (member): requester becomes pending reviewer and is notified.
  - `test_mark_ready_skips_creator_who_is_actor_guest_or_already_reviewer` (three sub-cases).
  - `test_mark_ready_without_reviewers_refused`: `ReviewError` code invalid, message "Add a reviewer first".
  - `test_changes_requested_wins`: one approve + one changes → changes_requested; issue moved per mapping, back move to in_review on `re_request`.
  - `test_re_request_keeps_approvals`: approved row untouched, changes row back to pending, notify only that reviewer.
  - `test_all_approved_moves_page_and_items`: approved, issue in completed state, notify includes ("page_approved", owner).
  - `test_approve_with_open_thread_stays_in_review`: review saved as approved, status in_review.
  - `test_only_reviewer_can_review` / `test_no_review_on_approved_or_rejected` / `test_no_reviewer_change_on_approved`: `ReviewError` forbidden/invalid.
  - `test_back_to_draft_from_approved_clears_ready_and_force`.
  - `test_force_requires_admin_and_is_recorded`: member → forbidden; admin → status set, `forced_by` set.
  - `test_inactive_reviewer_ignored`: pending reviewer deactivated, the other approved → approved on next `recompute`.
  - `test_first_reviewer_on_page_already_in_review`: page manually in_review; add reviewer keeps in_review, sets `ready_by` to adder, notifies.
  - `test_edited_since_approval_hash`: hash stored on approve; changing `description_stripped` changes `content_hash(page)`; changing `is_locked` does not.
  - `test_concurrent_last_approvals_move_once`: two reviewers approve in sequence on fresh page objects; `set_status` moves the item exactly once (moved list non-empty only once).
- [ ] **Step 2: Run them**, expect FAIL (module missing).
- [ ] **Step 3: Implement `reviews.py`** per the interfaces. Notify rules: `review_requested` to reviewers on ready, on re-request (only reset ones), on add while in_review/changes_requested; `approved`/`changes_requested` to page owner and `ready_by`; the review that makes the page Approved sends `page_approved` to the same people instead of `approved`; never to the actor. Wrap each action in `transaction.atomic()`.
- [ ] **Step 4: Run**, expect PASS.
- [ ] **Step 5: Commit** `feat(pages): derive page status from reviews`.

### Task 3: Resolving the last thread approves

**Files:**
- Modify: `apps/api/plane/majelan/pages/comment_views.py:87` (after `set_resolved`, when `resolved` is true, call `reviews.recompute(thread.page, project_id, user)` and enqueue notifications from its result — Task 5's function)
- Test: `apps/api/plane/tests/contract/api/majelan/test_page_comment_endpoints.py`

**Interfaces:** Consumes `recompute` (Task 2), `queue_review_notifications(page, actor, notify)` (Task 5; until Task 5 lands, call it as a no-op stub defined in Task 2's module — Task 5 replaces it).

- [ ] **Step 1: Write the failing test** `test_resolving_last_thread_approves_reviewed_page`: all reviewers approved, one open thread, the page owner (not a reviewer) resolves it → page status approved.
- [ ] **Step 2: Run**, FAIL. **Step 3: Implement.** **Step 4: Run**, PASS.
- [ ] **Step 5: Commit** `feat(pages): approve a reviewed page when its last thread is resolved`.

### Task 4: Endpoints and status lock

**Files:**
- Modify: `apps/api/plane/majelan/pages/views.py` (`PageStatusEndpoint.patch` lock; new `PageReviewersEndpoint`, `PageReviewerEndpoint`, `PageReviewEndpoint`)
- Modify: `apps/api/plane/majelan/app/urls.py` (three routes after `page-status`)
- Test: `apps/api/plane/tests/contract/api/majelan/test_page_reviewer_endpoints.py`

**Interfaces:**
- Consumes: Task 2 functions, `ReviewError`, `status_detail`, `visible_pages`.
- Produces routes and payload:
  - `GET|POST pages/<page_id>/reviewers/` (`name="page-reviewers"`, POST body `{reviewer_id, title?}`)
  - `DELETE pages/<page_id>/reviewers/<uuid:user_id>/` (`name="page-reviewer"`, body `{title?}`)
  - `POST pages/<page_id>/review/` (`name="page-review"`, body `{action: "ready"|"approve"|"request_changes"|"re_request"|"draft"|"force_approved"|"force_rejected", title?}`)
  - Response for all: `reviewers_detail(page, project_id, user, title) -> {status, ready_by, ready_at, forced_by, forced_at, can_force: bool, reviewers: [{id, display_name, avatar_url, state, reviewed_at, edited_since_approval}], work_items}` (`work_items` from `status_detail`).
  - `ReviewError` forbidden → 403, invalid → 400 `{"error": message}`; `OpenThreads` surfaces as 400 `{"error", "open_threads"}` only for `force_approved` (reviews save and return 200).
- `PageStatusEndpoint.patch`: if `active_reviewers` exists and the new status is not `draft`: admins are routed to `force`, others get 403 "This page has reviewers: its status follows their reviews". `draft` goes to `back_to_draft`.
- Permissions: `@allow_permission([ROLE.ADMIN, ROLE.MEMBER])`, archived pages 400, page lookup via `visible_pages` like `PageStatusEndpoint.page`.

- [ ] **Step 1: Write the failing tests**: `test_add_list_remove_reviewer`, `test_guest_cannot_be_added` (400), `test_review_flow_over_http` (ready → request_changes → re_request → approve x2 → approved), `test_member_patch_status_with_reviewers_forbidden` (403, status unchanged), `test_admin_patch_approved_forces`, `test_edited_since_approval_flag`.
- [ ] **Step 2: Run**, FAIL. **Step 3: Implement.** **Step 4: Run**, PASS.
- [ ] **Step 5: Commit** `feat(pages): add page reviewer endpoints`.

### Task 5: Notifications

**Files:**
- Create: `apps/api/plane/majelan/pages/review_notifications.py`
- Modify: `apps/api/plane/majelan/pages/reviews.py` (replace the stub), `apps/web/components/workspace-notifications/sidebar/notification-card/item.tsx` (line ~138 branch), `apps/web/components/majelan/pages/comments/notification.tsx` (add `PageReviewNotificationContent`), i18n `page_reviews.notification.{review_requested,approved,changes_requested,page_approved}`
- Test: `apps/api/plane/tests/unit/majelan/pages/test_review_notifications.py`

**Interfaces:**
- Produces: `queue_review_notifications(page, actor, notify: list[tuple[str, str]]) -> None` (calls `page_review_notifications.delay` on commit via `transaction.on_commit`); `@shared_task page_review_notifications(page_id: str, project_id: str, actor_id: str, notify: list[list[str]])` writing `Notification(entity_name="page", entity_identifier=page.id, sender=f"in_app:page_reviews:{verb}", triggered_by_id=actor_id, data={"page": {...same as comments}, "page_review": {"verb": verb}})`, receivers filtered with `notifications.can_open` and excluding the actor.
- Web: a notification with `data.page_review` renders `PageReviewNotificationContent` (verb text via `page_reviews.notification.${verb}`) and links with the existing page href helper (no thread param).

- [ ] **Step 1: Write the failing tests**: `test_review_requested_rows`, `test_actor_never_notified`, `test_receiver_without_access_skipped` (private page of another owner).
- [ ] **Step 2: Run**, FAIL. **Step 3: Implement** API and web. **Step 4: Run** API tests PASS; web `pnpm --filter web check:types` clean (see memory `plane-web-checks-in-container-clone` when the Mac is asleep).
- [ ] **Step 5: Commit** `feat(pages): notify page review events`.

### Task 6: Header reviewers popover

**Files:**
- Create: `apps/web/components/majelan/pages/reviewers-control.tsx`
- Modify: `apps/web/services/majelan/page-status.service.ts` (methods + `pageReviewersKey(pageId) = ["MX_PAGE_REVIEWERS", id]`), `packages/types/src/majelan/page-status.ts` (`TPageReviewState`, `TPageReviewer`, `TPageReviewersDetail`, `TPageReviewAction`), `apps/web/components/pages/header/actions.tsx:33` (render `<PageReviewersControl page={page} />` after `PageStatusControl`), `status-control.tsx` (when the reviewers detail has reviewers, the menu shows Draft for all and force entries only if `can_force`; mutate both SWR keys after any change), i18n `page_reviews.*` (buttons, states, "edited since approval", "Add a reviewer first", force labels)

**Interfaces:**
- Consumes: Task 4 payload.
- Produces: service methods `getReviewers(ws, proj, pageId, title?)`, `addReviewer(ws, proj, pageId, reviewerId, title?)`, `removeReviewer(ws, proj, pageId, reviewerId, title?)`, `reviewAction(ws, proj, pageId, action, title?)`, all returning `TPageReviewersDetail`.

- [ ] **Step 1: Build the popover**: trigger = `ButtonAvatars` of reviewers with a state icon each (check / cross / empty circle); content = one row per reviewer (avatar, name, state label, "edited since approval" under an approval), remove button on hover (hidden on Approved/Rejected), `MemberSelect` single select with `projectId` and `excludeIds` of current reviewers for "Add reviewer", then the action buttons the viewer may use: "Ready for review" (draft), "Approve" / "Request changes" (viewer is a reviewer, page in_review or changes_requested), "Re-request review" (changes_requested). Errors use `setToast` like `status-control.tsx`; the open-threads error routes to the comments pane the same way.
- [ ] **Step 2: Check** `pnpm --filter web check:types` and `check:lint` (no new warnings over the 412 baseline); manual check on a local stack if the Mac is awake, else in staging after deploy.
- [ ] **Step 3: Commit** `feat(web): add page reviewers to the page header`.

### Task 7: Docs and release

**Files:**
- Modify: `docs/fork/page-status.md` (new section `## Reviewers` and the Changes requested status in `## What moves, and when` and `## Project settings`), `docs/fork/README.md` if it lists the fork's migrations, the private wiki page `Page-status` (plane-infrastructure wiki).

- [ ] **Step 1: Write the docs**; humanizer pass on the prose.
- [ ] **Step 2: Full API test run** (command in Global Constraints), expect all PASS; types and lint clean.
- [ ] **Step 3: Commit** `docs: describe page reviewers`, open the fork PR, merge after review, tag `v1.5.1-mx.N` (annotated), bump in plane-infrastructure, and stop for the user's go on migration `majelan/0005` before deploying.
