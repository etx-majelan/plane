# Inline comments on pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Notion-like threads anchored to passages of project pages, with replies, resolve, @mentions, Plane notifications, Slack direct messages for mentions, and an Approved gate on open threads.

**Architecture:** A `pageComment` TipTap mark (attribute `threadId`) lives in the page's Yjs document and in every editor schema (browser, live, version view). Threads and comments live in fork tables under `plane.majelan.pages`, served by session routes next to the page status routes. A Celery task writes `entity_name="page"` notifications and sends Slack direct messages; the web gets a Comments tab in the page navigation pane and a page-aware notification card.

**Tech Stack:** Django/DRF + Celery (`apps/api`), TipTap 3 + y-tiptap (`packages/editor`), React + MobX + SWR (`apps/web`), `slack-sdk==3.27.1` (already a dependency, no new package).

**Spec:** `docs/superpowers/specs/2026-12-09-page-comments-design.md`

## Global Constraints

- Two releases: **Release N** = Task 1 only (the mark in both schemas, no way to create one). **Release N+1**, at least a day after N is deployed = every other task. Never merge Task 2+ into the release that first ships the mark.
- Migration `majelan/0004` is applied in production only after the user's explicit go.
- Fork code lives in `apps/api/plane/majelan/`, `apps/web/components/majelan/`, `apps/web/services/majelan/`, `packages/types/src/majelan/`; every upstream file touched gets an entry in `docs/fork/upstream-patches.md`.
- New files carry the fork header (`Copyright (c) 2026-present majelanX and contributors`, `AGPL-3.0-only`).
- Python lines ≤ 120 chars (ruff). Code comments in English, 1-3 lines.
- Write and create: project admins and members who can see the page (`visible_pages(user, project_id)` in `majelan/pages/views.py`). Guests: GET only. Archived page: everything read-only (400 `"An archived page is read-only"`).
- Resolve/reopen: thread author, page owner, project admins. Delete a comment: its author or a project admin; deleting a thread's first comment soft-deletes the thread.
- Notification `sender` values: `in_app:page_comments:mentioned`, `in_app:page_comments:replied`, `in_app:page_comments:created`. `data = {"page": {"id","name","project_id"}, "page_comment": {"thread_id","comment_id","quote","verb"}}` with `verb` in `mentioned|replied|created`.
- Slack: env `MX_SLACK_BOT_TOKEN`; unset = Slack off. Mentions only. Lookup cache: a day for a hit, an hour for a miss.
- Deep link: `/<slug>/projects/<project_id>/pages/<page_id>/?paneTab=comments&thread=<thread_id>`.
- i18n strings in `packages/i18n/src/locales/en` and `fr`.

## Review Focus

- A comment mark inside text that another user deletes while the thread composer is open: the thread is still created and listed under "Passage removed" (Task 8 test).
- A page duplicated or text pasted from another page carries marks of foreign thread ids: they render as plain text and are never listed (Task 8 test `ignores foreign thread ids`).
- A mention of a user who cannot open the page (private page, guest without `guest_view_all_features`, non-member): no Plane notification, no Slack message, no quote leak (Task 5 test).
- A user's inbox holding a page notification: the notification list, unread count and card render without the work item fields (Task 10 test + Task 5 API test).
- Slack text with `<!channel>`, `<https://evil|x>` or `&`: escaped, no channel ping (Task 6 test).

---

## Release N

### Task 1: The `pageComment` mark in every schema

**Files:**

- Create: `packages/editor/src/extensions/page-comment.ts`
- Modify: `packages/editor/src/constants/extension.ts` (enum `CORE_EXTENSIONS`: `PAGE_COMMENT = "pageComment"`)
- Modify: `packages/editor/src/extensions/core/without-props.ts` (`CoreEditorAdditionalExtensionsWithoutProps` gets `PageCommentMark`)
- Modify: `packages/editor/src/extensions/core/extensions.ts` (`CoreEditorAdditionalExtensions` returns `[PageCommentMark]`)
- Test: `packages/editor/src/extensions/__tests__/page-comment.test.ts`

**Interfaces:**

- Produces: `export const PageCommentMark: Mark` named `CORE_EXTENSIONS.PAGE_COMMENT`, attribute `threadId: string | null`, `inclusive: false`, `excludes: ""`, `parseHTML` `span[data-comment-thread-id]`, `renderHTML` `["span", {"data-comment-thread-id": threadId}, 0]`. No style, no commands in this task.

- [ ] **Step 1: Write the failing tests**

```ts
it("round-trips through HTML", () => {
  const html = '<p>a <span data-comment-thread-id="t1">b</span> c</p>';
  // Editor with StarterKit + PageCommentMark, setContent(html)
  expect(editor.getHTML()).toContain('data-comment-thread-id="t1"');
});
it("keeps two overlapping threads", () => {
  // nested spans t1 > t2 on the same text: both marks present on the text node
});
it("survives the server codecs", () => {
  // getBinaryDataFromDocumentEditorHTMLString(html) then
  // getAllDocumentFormatsFromDocumentEditorBinaryData(binary, false):
  // contentHTML contains the text "b" and data-comment-thread-id="t1"
});
it("does not extend when typing at its end", () => {
  // cursor right after "b", insertContent("x"): "x" carries no pageComment mark
});
```

- [ ] **Step 2: Run** `run-on auto 'cd packages/editor && pnpm vitest run src/extensions/__tests__/page-comment.test.ts'` — Expected: FAIL (module not found).
- [ ] **Step 3: Implement `PageCommentMark`** in `page-comment.ts`, modelled on `custom-color.ts`; register it in the two lists and the enum.
- [ ] **Step 4: Run** the test, then `pnpm turbo run check:types --filter=@plane/editor --filter=live --filter=web` — Expected: PASS, exit 0.
- [ ] **Step 5: Docs + commit** — entry in `docs/fork/upstream-patches.md` (the three editor files, why the mark ships before any UI). `git commit -m "feat(editor): add the page comment mark to every editor schema"`.
- [ ] **Step 6: Release N** — PR, merge, tag the next `v1.5.1-mx.N`, deploy through plane-infrastructure as for mx.7, check a page with no comments still opens and saves. Note the deploy time: Release N+1 waits at least a day.

## Release N+1

### Task 2: Thread and comment models

**Files:**

- Modify: `apps/api/plane/majelan/pages/models.py`
- Create: `apps/api/plane/majelan/migrations/0004_page_comments.py` (`makemigrations majelan`, as in the memory note for `~/plane-ps`)
- Test: `apps/api/plane/tests/unit/majelan/pages/test_comments.py`

**Interfaces:**

- Produces: `PageCommentThread(BaseModel)` table `majelan_page_comment_threads`: `page` FK `db.Page` cascade `related_name="majelan_comment_threads"`, `project` FK `db.Project` cascade, `workspace` FK `db.Workspace` cascade, `quote` TextField (capped at `QUOTE_MAX = 500` chars on write), `resolved_at` DateTimeField null, `resolved_by` FK user null `SET_NULL`; property `is_open`. `PageComment(BaseModel)` table `majelan_page_comments`: `thread` FK cascade `related_name="comments"`, `comment_html` TextField, `comment_stripped` TextField, `edited_at` DateTimeField null. Index on `(page, deleted_at)`.
- Produces: `open_thread_count(page) -> int` in `majelan/pages/comments.py` (threads not resolved, not deleted).

- [ ] **Step 1: Failing test** `test_open_thread_count_ignores_resolved_and_deleted`: 3 threads, one resolved, one soft-deleted → `open_thread_count(page) == 1`.
- [ ] **Step 2: Run** with the DB test stack (`--create-db`) — Expected: FAIL (import error).
- [ ] **Step 3: Implement** the models, `open_thread_count`, the migration.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): add page comment threads and comments`.

### Task 3: Thread and comment routes

**Files:**

- Create: `apps/api/plane/majelan/pages/comments.py` (logic), `apps/api/plane/majelan/pages/comment_views.py`
- Modify: `apps/api/plane/majelan/app/urls.py` (after the page status routes)
- Test: `apps/api/plane/tests/contract/app/majelan/test_page_comment_endpoints.py` (reuse `client_for` and `make_page` from the page status tests)

**Interfaces:**

- Consumes: Task 2 models; `visible_pages`, `bad_request` from `majelan/pages/views.py` / `majelan/github/views.py`; `validate_html_content` from `plane/utils/content_validator.py` for `comment_html`.
- Produces routes (prefix `workspaces/<slug>/projects/<project_id>/pages/<page_id>/`):
  - `comment-threads/` GET → `[{id, quote, created_by, created_at, resolved_at, resolved_by, comments: [{id, comment_html, created_by, created_at, edited_at}]}]` (non-deleted, creation order); POST `{"quote", "comment_html"}` → 201 thread.
  - `comment-threads/<thread_id>/` PATCH `{"resolved": bool}` → thread; DELETE → 204.
  - `comment-threads/<thread_id>/comments/` POST `{"comment_html"}` → 201 comment.
  - `comment-threads/<thread_id>/comments/<comment_id>/` PATCH `{"comment_html"}` (author only, sets `edited_at`) → comment; DELETE → 204.
- Produces: `queue_comment_notifications(comment_id: str, verb: str, old_html: str | None)` called on create/edit via `transaction.on_commit` (defined in Task 5; stub it here as a no-op import target).

- [ ] **Step 1: Failing tests**, one per rule: member creates a thread (201, first comment stored); guest GET 200, guest POST 403; non-owner on a private page 404; archived page POST/PATCH/DELETE 400; empty `comment_html` 400; reply on a resolved thread allowed; resolve by author/owner/admin 200, by another member 403; reopen sets `resolved_at` null; delete first comment soft-deletes the thread (gone from GET); delete someone else's comment as member 403, as admin 204; thread of another page under this page's URL 404.
- [ ] **Step 2: Run** — Expected: FAIL (404 on routes).
- [ ] **Step 3: Implement** the views (`@allow_permission([ROLE.ADMIN, ROLE.MEMBER])` on writes, `[ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST]` on GET) and the logic in `comments.py`.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): add page comment thread routes`.

### Task 4: Approved gate and page versions

**Files:**

- Modify: `apps/api/plane/majelan/pages/automation.py` (`set_status`), `apps/api/plane/majelan/pages/views.py` (`PageStatusEndpoint.patch`)
- Modify: `apps/api/plane/bgtasks/page_version_task.py` (upstream)
- Test: `apps/api/plane/tests/unit/majelan/pages/test_automation.py`, `apps/api/plane/tests/contract/app/majelan/test_page_status_endpoints.py`, `apps/api/plane/tests/unit/majelan/pages/test_comments.py`

**Interfaces:**

- Produces: `class OpenThreads(Exception)` with `.count: int` in `automation.py`; `set_status` raises it for `approved` when `open_thread_count(page) > 0`, checked after the `select_for_update`. The view answers 400 `{"error": "Resolve the page's open discussions first", "open_threads": n}`.
- Produces: `strip_comment_marks(html: str | None) -> str` in `majelan/pages/comments.py` (unwraps `span[data-comment-thread-id]`, keeps children). `track_page_version` compares `strip_comment_marks(old) != strip_comment_marks(new)`.

- [ ] **Step 1: Failing tests**: `test_approved_refused_with_open_threads` (400, `open_threads == 2`, status unchanged, no work item moved); `test_rejected_allowed_with_open_threads`; `test_approved_after_resolving`; `test_marks_only_save_creates_no_version` (old/new HTML differ only by a span → no `PageVersion`); `test_real_edit_with_marks_creates_version`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(api): block approving a page with open discussions` and, separately, `fix(api): do not version saves that only add comment marks`.

### Task 5: Plane notifications

**Files:**

- Create: `apps/api/plane/majelan/pages/notifications.py`
- Modify: `apps/api/plane/app/views/notification/base.py` (list: `entity_name__in=["issue", "page"]`; the `is_inbox_issue` annotation keeps working for page rows), `apps/api/plane/bgtasks/email_notification_task.py` (`stack_email_notification` filters `entity_name="issue"`)
- Test: `apps/api/plane/tests/unit/majelan/pages/test_comment_notifications.py`, a contract test on the notification list

**Interfaces:**

- Consumes: `extract_comment_mentions`, `get_new_comment_mentions` from `plane/bgtasks/notification_task.py`; `PAGE_ACCESS` rules as in `visible_pages` plus `ProjectMember` (active) and the project's `guest_view_all_features`.
- Produces: `@shared_task page_comment_notifications(comment_id: str, verb: str, old_html: str | None = None)`; `recipients(comment, verb, old_html) -> dict[user_id, reason]` (`reason` in `mentioned|replied|created`, first reason wins, actor excluded, only users who can open the page). The Task 3 stub `queue_comment_notifications` calls `.delay`.

- [ ] **Step 1: Failing tests**: mention → one `mentioned` row with the spec's `data` shape; reply → earlier authors get `replied`, a mentioned earlier author gets only `mentioned`; new thread → page owner gets `created`; actor never notified; private page mention of another member → nothing; guest mention → nothing unless `guest_view_all_features` and public page; edit adds only new mentions; no `EmailNotificationLog` rows; the notification list endpoint returns page rows for the receiver.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS, plus the existing `notification` contract tests.
- [ ] **Step 5: Commit** `feat(api): notify mentions, replies and new threads on page comments`.

### Task 6: Slack direct messages

**Files:**

- Create: `apps/api/plane/majelan/slack.py`
- Test: `apps/api/plane/tests/unit/majelan/test_slack.py`

**Interfaces:**

- Produces: `slack_client() -> WebClient | None` (None when `MX_SLACK_BOT_TOKEN` unset, read on each call); `slack_user_id(email: str) -> str | None` (`users_lookupByEmail`, Django cache key `majelan:slack:user:<email>`, 86400 s hit / 3600 s miss); `escape(text: str) -> str` (`&`→`&amp;`, `<`→`&lt;`, `>`→`&gt;`); `send_mention_dms(comment, user_ids: list) -> None` (`chat_postMessage(channel=<slack user id>, text=fallback, blocks=[section "<actor> mentioned you on *<page name>*", section quote, section comment_stripped trimmed to 500, actions button "Open the thread" → deep link]`). Every `SlackApiError`/network error is logged with `log_exception` and swallowed. This task also makes `page_comment_notifications` (Task 5) call `send_mention_dms(comment, <mentioned user ids>)` after the Plane rows are saved.

- [ ] **Step 1: Failing tests** (WebClient mocked): token unset → no client call; unknown email → no message, miss cached; message text escapes `<!channel>` and `<https://evil|x>`; button URL is the deep link; an API error does not raise.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(api): send a Slack direct message to people mentioned in page comments`.

### Task 7: Editor API for comments

**Files:**

- Modify: `packages/editor/src/types/editor-extended.ts`, `packages/editor/src/extensions/page-comment.ts`, `packages/editor/src/helpers/editor-ref.ts`, `packages/editor/src/components/menus/bubble-menu/root.tsx`
- Test: `packages/editor/src/extensions/__tests__/page-comment.test.ts`

**Interfaces:**

- Produces in `editor-extended.ts`:

```ts
export type TPageCommentHandler = {
  onAddComment: (selection: { from: number; to: number; text: string }) => void;
  onThreadClick: (threadId: string) => void;
};
export type IEditorPropsExtended = { commentHandler?: TPageCommentHandler };
export type TExtendedEditorRefApi = {
  setCommentMark: (threadId: string, range: { from: number; to: number }) => boolean;
  getCommentThreadIds: () => string[]; // unique, document order
  scrollToCommentThread: (threadId: string) => void;
  setCommentHighlights: (openIds: string[], activeId: string | null) => void;
};
```

- `setCommentMark` maps the range through changes made since `onAddComment` (the extension keeps a pending range in plugin state) and returns false when the range is now empty; it must work when the editor is not editable (locked page). Highlights are a ProseMirror decoration plugin (`page-comment` / `page-comment--active` classes); clicking a decorated span calls `onThreadClick`. Bubble menu: a Comment button and `Mod-Alt-m` when `commentHandler` is set, the selection is non-empty and not in a code block or the title.

- [ ] **Step 1: Failing tests**: `setCommentMark` on a non-editable editor adds the mark; range deleted before the call → returns false; `getCommentThreadIds` order and uniqueness; `ignores foreign thread ids` → `setCommentHighlights(["t1"], null)` decorates t1 only, a `t9` mark gets no class.
- [ ] **Step 2-4: Run / implement / run.** Also `check:types` for editor and web.
- [ ] **Step 5: Docs + commit** — upstream-patches entries; `feat(editor): add comment commands, highlights and the bubble menu button`.

### Task 8: Comments tab

**Files:**

- Create: `packages/types/src/majelan/page-comments.ts` (export from the majelan index), `apps/web/services/majelan/page-comments.service.ts`, `apps/web/components/majelan/pages/comments/` (`root.tsx`, `thread.tsx`, `composer.tsx`)
- Modify: `apps/web/components/pages/navigation-pane/tab-panels/index.ts` (`"comments"` in `TPageNavigationPaneTab`, both lists), `tab-panels/root.tsx` (render the fork's root), `apps/web/components/pages/editor/editor-body.tsx` (`extendedEditorProps.commentHandler`), i18n `page_navigation_pane.tabs.comments` and `page_comments.*`

**Interfaces:**

- Consumes: Task 3 routes, Task 7 ref API and handler, `LiteTextEditor` (`components/editor/lite-text`) as in `components/comments/comment-create.tsx` with mentions over the project members.
- Produces: `PageCommentService` (`listThreads`, `createThread`, `updateThread`, `deleteThread`, `createComment`, `updateComment`, `deleteComment`), SWR key `pageCommentThreadsKey(workspaceSlug, projectId, pageId)`; types `TPageCommentThread`, `TPageComment`.
- Behavior: tab label with the open count; open threads in `getCommentThreadIds()` order, then "Passage removed" (open threads with no mark), then collapsed Resolved; `?thread=` selects and scrolls; refetch every 30 s while the tab is open, on window focus, and when `getCommentThreadIds()` returns an unknown id; after each fetch call `setCommentHighlights(openIds, activeId)`. `onAddComment` opens the tab with a composer showing the quote; submit → `createThread` → `setCommentMark(thread.id, range)`. Guests and archived pages: no composer, no buttons.

- [ ] **Step 1: Implement**, then `pnpm turbo run check:types --filter=web` and `apps/web` `pnpm check:lint` — Expected: exit 0, no new lint errors (baseline 412 warnings).
- [ ] **Step 2: Manual check** on the local stack: two browsers, A comments, B sees the highlight and the thread after refetch, replies, A resolves, highlight disappears; delete the passage → "Passage removed"; locked page → still commentable by a member; guest → read-only.
- [ ] **Step 3: Commit** `feat(web): add the page Comments tab`.

### Task 9: Approved gate in the status menu

**Files:**

- Modify: `apps/web/components/majelan/pages/status-control.tsx`, i18n

**Interfaces:**

- Consumes: Task 4's 400 body `{error, open_threads}`.
- Behavior: on that 400, an error toast "Resolve the N open discussions before approving" and navigate to `?paneTab=comments`.

- [ ] **Step 1: Implement**, types + lint. **Step 2: Manual check**: Approved with an open thread → toast + tab; after resolving → Approved works.
- [ ] **Step 3: Commit** `feat(web): explain why a page with open discussions cannot be approved`.

### Task 10: Page notifications in the inbox

**Files:**

- Modify: `apps/web/components/workspace-notifications/sidebar/notification-card/item.tsx`, `content.tsx`, `apps/web/store/notifications/workspace-notifications.store.ts`, `packages/types/src/workspace-notifications.ts` (`TNotificationData` gets optional `page` and `page_comment`), i18n

**Interfaces:**

- Behavior: every `data?.issue_activity.x` read becomes `data?.issue_activity?.x` first; when `entity_name === "page"` the card shows the page name, the verb text (`mentioned you` / `replied` / `commented on your page`) and the quote, and clicking marks read and navigates to the deep link (no `setPeekIssue`).

- [ ] **Step 1: Implement**, types + lint. **Step 2: Manual check**: an inbox with one issue and one page notification renders both; the page one opens the thread.
- [ ] **Step 3: Commit** `feat(web): show page comment notifications in the inbox`.

### Task 11: Docs, infra and Release N+1

**Files:**

- Create: `docs/fork/page-comments.md` (like `page-status.md`: what it does, rights, notifications, Slack app setup with scopes `chat:write`, `users:read.email` and `MX_SLACK_BOT_TOKEN`, the two-release rule)
- Modify: `docs/fork/README.md` (bullet + spec link), `docs/fork/page-status.md` (Approved rule), `docs/fork/upstream-patches.md` (any file not yet listed)
- plane-infrastructure (separate repo, separate PR): optional `MX_SLACK_BOT_TOKEN` secret wired into the api and worker env, its doc.

- [ ] **Step 1: Write the docs**; grep `docs/` for "comment" and "Approved" and fix anything now false.
- [ ] **Step 2: Full API suite** in the test stack, editor vitest, web types + lint — Expected: all green or only pre-existing failures, listed.
- [ ] **Step 3: PR, review, merge, tag**, at least a day after Release N.
- [ ] **Step 4: Ask the user for the go on migration `majelan/0004`**, then deploy through plane-infrastructure; check `/api/.../comment-threads/` answers on page 54a78c69 and an inbox renders.
- [ ] **Step 5: Slack**: ask a Slack admin to install the app, store the token, check one mention DM end to end.
