# Page reviewers: design

## Intent

Plan and spec pages drive their work items through a page status (`docs/fork/page-status.md`): Draft, In review, Approved, Rejected. Today any project member sets that status from a menu, and nothing records who approved. When a decision needs several people, nobody can tell from the page who has agreed and who has not answered yet.

This adds PR-style reviews: the page names its reviewers, each reviewer approves or requests changes, the page header lists who approved, who is pending and who requested changes, and the page becomes Approved by itself once every reviewer has approved. Approved is what moves the page's work items to their done state and, by team rule, what allows filing the work items of a plan, so it has to mean "everyone named agreed".

Example: "INFRA-84 Specialized agents plan for Kiln" is written. Aurélien adds Christophe and Serge as reviewers and clicks "Ready for review": the page goes In review and both are notified. Serge requests changes: the page goes Changes requested. Aurélien edits the plan and clicks "Re-request review": Serge is pending again, Christophe's approval stays. Serge approves, no comment thread is open, the page goes Approved and INFRA-84 moves to its mapped state.

## Goals

- A list of reviewers per page: any active member or admin of the page's project (no guests), added or removed from the page header.
- Each reviewer has one current review: pending, approved or changes requested.
- A new page status, Changes requested, between In review and Approved.
- The status is derived from the reviews when the page has reviewers:
  - Draft until a human marks the page "Ready for review"; reviewers added during Draft are not notified yet.
  - In review once ready, while some reviewers are pending and none requests changes.
  - Changes requested as soon as one reviewer requests changes.
  - Approved when every reviewer approved and no comment thread is open (the existing gate).
- "Re-request review" (from Changes requested): the page goes back to In review; reviewers who requested changes become pending; approvals stay.
- An approval survives later edits; the list shows "edited since approval" for a reviewer whose approval predates the last content change.
- When a page has reviewers, the manual status menu is locked: only a project admin can force Approved or set Rejected, and the forced change is recorded (who, when).
- A page whose title names a work item (the existing title-key rule) gets that work item's creator added as a reviewer when it goes In review, unless the creator is the person marking it ready, is not an active member or admin of the page's project, or is already a reviewer.
- Plane in-app notifications: review requested (to each reviewer, when the page goes In review or when a reviewer is added to a page already In review or Changes requested), approved and changes requested (to the page owner and to whoever marked the page ready).
- The work item mapping gets a `changes_requested` entry, with the same back moves as the GitHub connector: In review -> Changes requested and back.

## Non-goals

- Review history: only the current review of each reviewer is kept (approach B below, a journal of reviews, can be added later without breaking this).
- Default reviewers per project (CODEOWNERS-like), team or group reviewers, a minimum approval count.
- Review comments attached to a review: discussion stays in the inline comment threads.
- Slack messages for review events (they come later through the existing Slack app, once its token is set).
- Email notifications.
- Agents starting a review through an API token: there is no token route for page status today; see Left open.
- Reviews on workspace pages (pages outside a project).

## Anti-goals

- A page with reviewers reaching Approved while a reviewer has not approved, other than by an admin's recorded force.
- Reviewers notified about a page still in Draft.
- A typo fix wiping approvals.
- Pages without reviewers behaving differently from today: the manual menu stays as it is for them.

## Constraints

- Status changes go through `set_status` (`plane/majelan/pages/automation.py`): it locks the page row, applies the open-threads gate and moves the title's work items as the acting user. The derived status must reuse it, not duplicate it.
- Work item moves only count the page's projects where the actor is an active member or admin (role >= 15). For a derived change, the actor is the person whose action caused it (the reviewer who approved, the person who marked the page ready).
- `advance` is forward-only with explicit back moves; the page mapping currently only has `back_from={"draft": "in_review"}`.
- The web title is saved through a throttled reaction; the status endpoint already takes the title on screen. Review actions take it too, so the auto-added requester and the work item moves follow the title the user sees.
- `Page.updated_at` changes on any save (name, lock, parent, live binary saves), so it cannot tell a content edit; see "Edited since approval".
- New tables need migration `majelan/0005`, applied only with the user's explicit go.
- In-app notification code assumes `entity_name="issue"` in places; page comment notifications already handle `entity_name="page"` and their sender prefix, so review notifications follow that path.

## Approaches

- **A. One row per reviewer holding its current review** (chosen). A `PageReviewer` table; every review action calls one function that recomputes the page status and applies it through `set_status`. Simple reads, answers "who approved, who is pending" directly. No history of earlier reviews.
- **B. A journal of reviews, like GitHub.** One row per review submitted; a reviewer's state is their latest row. Keeps history, at the cost of heavier reads and more code for a need nobody stated.

The user picked A (2026-12-11).

## Design

### Data

`PageReviewer` (`majelan_page_reviewers`, BaseModel):

- `page` FK to `db.Page` (cascade), `reviewer` FK to `db.User` (cascade)
- `state`: `pending` | `approved` | `changes_requested`, default `pending`
- `reviewed_at`: when the current non-pending state was set, null when pending
- `content_hash`: hash of the page content when the reviewer approved, empty otherwise
- unique (`page`, `reviewer`) among non-deleted rows; `added_by` comes from BaseModel `created_by`

`PageStatus` gains:

- status value `changes_requested`
- `ready_by` (FK user, null) and `ready_at`: who marked the page ready for review
- `forced_by` (FK user, null) and `forced_at`: set when an admin forces Approved or Rejected on a page with reviewers, cleared on the next derived change

`PageStatus.updated_by` is already written by BaseModel's current-user hook through the request; the minor "empty updated_by" noted earlier is checked during the build and fixed if the derived path leaves it empty.

### Status rules

One function, `recompute(page, actor, title)`, runs after every review action and returns the status `set_status` should apply:

- no reviewers: no change (manual menu, as today)
- `ready_at` null: Draft
- any `changes_requested`: Changes requested
- all `approved`: Approved (`set_status` raises OpenThreads if a thread is open; the review is still saved and the status stays In review, the client shows the same "resolve the open discussions" toast as today)
- otherwise: In review

Actions:

- add reviewer / remove reviewer: any active member or admin (a private page accepts only its owner as reviewer; removing a reviewer whose state is changes requested is limited to that reviewer or a project admin), on a Draft, In review or Changes requested page; refused on Approved and Rejected pages (send the page back to Draft first). Adding the first reviewer to a page already In review (set through today's menu) keeps it In review, sets `ready_by/ready_at` to the adder and notifies the reviewer, so existing pages need no backfill. Removing the last pending reviewer can make the page Approved; the remover is the actor.
- ready for review: any active member or admin, from Draft with at least one reviewer after the requester auto-add (otherwise refused with "add a reviewer first"). Sets `ready_by/ready_at`, auto-adds the title's work item creators, notifies all reviewers.
- review (approve / request changes): only the reviewer themselves, only while the page is In review or Changes requested. A reviewer may change their review any time in those states.
- re-request review: any active member or admin, from Changes requested: `changes_requested` rows go back to `pending`, notifications to those reviewers.
- back to draft: any active member or admin; clears `ready_at`, keeps reviews.
- force (admin only): Approved (bypasses pending reviewers, still blocked by open threads) or Rejected; recorded in `forced_by/forced_at`. Once a page has reviewers, Rejected is reachable only this way. Approved and Rejected are final for reviews: no review, reviewer change or re-request is accepted; the only way out is back to Draft, which clears the force and `ready_at`.
- resolving the last open thread of a page whose reviewers all approved runs `recompute`: the page goes Approved, the person who resolved the thread is the actor (`comments.set_resolved` calls it).

The status `PATCH` endpoint refuses manual changes on a page with reviewers, except for admins forcing Approved or Rejected and anyone sending the page back to Draft.

Mapping: `default_mapping` gains `"changes_requested": None` (no move); the project settings page shows the new row. Back moves passed to `advance`: from Changes requested to In review leaves the `changes_requested` state (`{"in_review": "changes_requested"}`), mirroring `github/automation.py` `BACK_FROM`, and the existing `{"draft": "in_review"}` (also used from Changes requested to Draft). No back move out of Approved: Approved is final for reviews.

### Edited since approval

On approve, store a hash of the page's `name` and `description_stripped`. The list shows "edited since approval" when the current hash differs. This ignores saves that change nothing visible (lock, parent, binary resaves). It relies on `description_stripped` being up to date, which the live server's description save already maintains.

### Endpoints (session, web only)

Under the existing `P` prefix in `plane/majelan/app/urls.py`:

- `GET pages/<page_id>/reviewers/` -> `{status, ready_by, ready_at, forced_by, reviewers: [{id, display_name, avatar, state, reviewed_at, edited_since_approval}]}`
- `POST pages/<page_id>/reviewers/` `{reviewer_id}` and `DELETE pages/<page_id>/reviewers/<user_id>/`
- `POST pages/<page_id>/review/` `{action: ready | approve | request_changes | re_request | draft, title}`

All return the reviewers payload plus the status detail (work items), so the header refreshes from one response. Same visibility rule as the status endpoint (`visible_pages`), archived pages refused.

### Web

- `PageStatusControl` (`apps/web/components/majelan/pages/status-control.tsx`): the badge gains the Changes requested variant (danger/orange); when the page has reviewers the status menu only shows the entries the user may use (Draft for all, force entries for admins).
- A reviewers popover next to the badge: avatars with a state icon (check, cross, empty circle), "edited since approval" under an approval, an "Add reviewer" member picker (project members, no guests), remove on hover, and the action buttons that apply to the viewer: "Ready for review", "Approve" / "Request changes" (reviewers), "Re-request review".
- i18n strings in the fork's existing `page_status` namespace.

### Notifications

A `page_review_notifications` task next to `page_comment_notifications`, same `Notification` shape (`entity_name="page"`, sender `in_app:page_reviews:<verb>`, `data.page`), receivers filtered by `can_open`, never the person who acted. One notification per review ("approved", "requested changes"); the review that makes the page Approved sends "approved the page, now Approved" instead. The inbox item renders the verb ("requested your review", "approved", "requested changes").

### Tests

Unit tests next to `tests/unit/majelan/pages/test_automation.py`: the recompute table (no reviewers, draft, mixed, all approved, open thread), requester auto-add (creator is actor, not a member, already a reviewer, two keys), re-request keeping approvals, permissions (non-reviewer approving, guest, admin force), the hash, the mapping back moves.

## Release

One release (schema and UI together; no Yjs mark this time, so no two-step release): fork PR, tag `v1.5.1-mx.N`, plane-infrastructure bump, migration `majelan/0005` with the user's go. Docs: `docs/fork/page-status.md` and the private wiki page `Page-status`.

## Left to the builder

- Popover layout and icons, within the sketch above.
- Hash function (any stable digest).
- Query shapes and serializer names.
- Membership checks on a page shared across projects use the URL project, as the existing endpoints do.

## Left open

- Agents starting a review: the user allows an agent to mark a page In review when the page comes from a work item (its creator is then the reviewer). No API-token route exists for page status, and agents today write pages from scripts. Decided with the page-to-work-items design (`plane-page-to-tickets-design`), not in this release.
