# Inline comments on pages: design

## Intent

The team writes plans and specs as Plane pages, then decides on them (see the page status, `docs/fork/page-status.md`). Before the decision, the author and colleagues need to add details, ask questions and settle points on a given passage, the way Notion comments work. Community Edition has no page comments (they are a paid feature upstream), so today the discussion happens elsewhere and the page does not show what is still open.

Example: the plan page "INFRA-84 Specialized agents plan for Kiln" is In review. A colleague selects "one agent per repository", opens a thread ("why not per team?"), and mentions the author, who gets a Plane notification, answers in the thread and resolves it. While a thread is still open, the page cannot be set to Approved.

## Goals

- Select a passage of a project page and open a thread on it; the passage stays highlighted while the thread is open.
- Reply to a thread, edit or delete one's own comments, resolve and reopen a thread.
- @mention users in comments, with the same mention picker and markup as work item comments.
- Plane in-app notifications for mentions, replies and new threads.
- A Slack direct message to each person mentioned in a comment.
- A Comments tab in the page side pane listing the page's threads; clicking a highlight opens its thread, clicking a thread scrolls to its passage.
- An open thread blocks setting the page to Approved.

## Non-goals

- Suggested edits (Notion's "suggest" mode).
- Comments on the whole page without a passage.
- Email notifications for page comments.
- Slack messages in channels, and Slack messages for replies or new threads (Plane notifications only).
- Reactions, attachments or images in comments.
- Comments on workspace pages or in apps/space (the fork publishes no pages there).
- Comments in the version history view.

## Anti-goals

- Page text disappears for anyone because a client does not know the comment mark (see Rollout).
- A comment, a reply or a resolve changes the page text or creates a page version.
- A notification shows a quote or a comment to someone who cannot open the page.
- A page is approved over a question nobody answered.

## Approaches

How a comment is anchored to its passage (chosen by the user):

1. A mark in the page's Yjs document (chosen). The passage carries an invisible mark holding the thread id; threads and comments live in the database. The highlight follows the text through edits, cut and paste, and concurrent typing, because Yjs carries it. Cost: a new mark in the editor package, on the browser and on the live server.
2. An anchor stored next to the document (the quote and its position). No editor change, but the anchor drifts or breaks as soon as the page is edited, which is exactly when a page under discussion changes.
3. Comments on the whole page, like work item comments. Quick, but it loses "on this passage", which is the request.

Notifications (chosen by the user): Plane in-app notifications and @mentions, over no notification at all.

Slack (chosen by the user): a direct message to each mentioned person, over a post in a shared channel such as "Plane - notifications". A channel would show quotes to people who cannot open the page and turn personal mentions into noise.

Approval (chosen by the user): an open thread blocks Approved, over only showing a count.

## Behavior

### Who can do what

- See threads and comments: anyone who can see the page (`ProjectPagePermission`, GET).
- Open a thread, reply, edit or delete one's own comment: project admins and members who can see the page. Guests only read. Opening a thread writes the mark into the Yjs document, and the live server opens pages read-only for guests (`live-access`, `read_only` is true only for a guest who is not the owner). Replies go through the API only, but they follow the same rule so a guest is never half able to comment.
- A locked page still accepts new threads from admins and members: the lock is enforced by the editor, not by live, and the mark is applied by a command, not by typing. The mark changes no text.
- An archived page: threads are read-only (no new thread, reply, edit, delete, resolve).
- Resolve and reopen: the thread's author, the page owner and project admins.
- Delete a comment: its author, and project admins. Deleting the first comment of a thread deletes the thread (soft delete), and its mark becomes plain text.

### The mark

- A TipTap mark `pageComment` with one attribute `threadId`, rendered as `<span data-comment-thread-id="...">`, parsed from that same tag.
- `inclusive: false`, so typing at the edge does not extend it; `excludes: ""`, so threads can overlap on the same text.
- Added to `CoreEditorExtensions` (browser) and `CoreEditorExtensionsWithoutProps` (live server, PDF export, version view schema) in `packages/editor`, with a `CORE_EXTENSIONS` name.
- The mark carries no style. The highlight is a decoration computed from the thread list the web app fetches: open threads of this page are highlighted, the active one stronger. Resolved threads, deleted threads, and thread ids that are not this page's (a duplicated page, text pasted from another page) are plain text. Resolving and reopening never touch the document.
- The editor ref API gets the members the web needs: apply the mark with a thread id to the current selection, read the current selection's text and range, list the thread ids in document order, scroll to a thread's first mark, set the highlighted and active thread ids. They go through the `TExtendedEditorRefApi` extension point.

### Creating a thread

1. The user selects text. The bubble menu shows a Comment button (and `Mod-Alt-M`); empty selections, titles and code blocks offer none.
2. The side pane opens on the Comments tab with a composer showing the quote.
3. On submit, the web posts the thread with its first comment and the quote, receives the thread id, then applies the mark to the selection's range (mapped through any change made meanwhile). If the range has been deleted, the thread stays without a passage.
4. A thread whose marks are all gone (passage deleted, or the mark never applied) is listed under "Passage removed" with its quote; it can still be answered and resolved.

### Side pane

- A `comments` tab in the page navigation pane (`PAGE_NAVIGATION_PANE_TABS_LIST`, the ordered list and the panel switch in `tab-panels/root.tsx`), with an open thread count.
- Open threads in document order, then "Passage removed", then a collapsed Resolved section.
- Each thread: the quote, its comments (author, date, edited mark), a reply composer, Resolve or Reopen, and an edit or delete menu on one's own comments.
- `?paneTab=comments&thread=<id>` opens the pane on a thread and scrolls to its passage; notifications use it.
- Other people's new threads arrive with the document (the mark) and their content with a refetch of the thread list when an unknown thread id appears in the document; replies arrive by refetching while the pane is open (interval is the builder's call, about 30 s) and when the window regains focus.

### Notifications

- In-app only. `Notification` rows with `entity_name="page"`, `entity_identifier=<page id>`, `project=<page's project>`, `sender` `in_app:page_comments:mentioned`, `:replied` or `:created`, and `data = {"page": {"id", "name", "project_id"}, "page_comment": {"thread_id", "comment_id", "quote", "verb"}}`, with `message_html`/`message_stripped` from the comment.
- Recipients, actor excluded, one notification per person per comment, the first matching reason wins:
  1. users mentioned in the comment (`extract_comment_mentions` on the comment HTML, new mentions only on edit);
  2. on a reply, the authors of the thread's earlier comments;
  3. on a new thread, the page owner.
- Only people who can open the page are notified: a private page notifies nobody but its owner, a guest only when the project sets `guest_view_all_features` and the page is public. Others are dropped silently.
- Created by a Celery task after the comment is saved.
- No `EmailNotificationLog` row is written: `stack_email_notification` reads every row and treats it as a work item. As a guard, that task also gets `entity_name="issue"` in its filter.
- API: the notification list (`app/views/notification/base.py`, `entity_name="issue"` filter and its Issue join) and the unread count endpoint accept `page` notifications.
- Web: the notification card handles `entity_name === "page"` (page name, "mentioned you" / "replied" / "commented on your page", the quote) and opens the page with `?paneTab=comments&thread=<id>` instead of a work item peek. The `data?.issue_activity.field` reads in `item.tsx` and `content.tsx` become optional first, so a page notification never crashes an inbox; the store's `issue_id` stays undefined for pages.

### Slack direct messages

- Sent for mentions only, to the same recipients as the `mentioned` Plane notification (so never to someone who cannot open the page), by the same Celery task, after the Plane notification is created. A Slack failure is logged and never undoes the comment or the Plane notification.
- Content: "<actor> mentioned you on <page name>", the quote, the comment as plain text (trimmed), and an "Open the thread" button linking to the page with `?paneTab=comments&thread=<id>`. Text from users is escaped for Slack (`&`, `<`, `>`), so a comment cannot tag `@channel` or forge a link.
- The Slack user is found by the Plane user's email (`users.lookupByEmail`); the answer is cached (a day for a hit, an hour for a miss). No match, no message.
- A Slack app of our own, bot scopes `chat:write` and `users:read.email`. `chat.postMessage` to the user id opens the direct message with the app.
- Config: `MX_SLACK_BOT_TOKEN`, read on each call like the GitHub module's settings (`majelan/github/config.py`); unset means Slack is off. The token is a secret in plane-infrastructure. Installing the app needs a Slack workspace admin; the feature ships off until then.
- Tests: recipients and escaping with the Slack client mocked; no call when the token is unset.

### Approved gate

- `set_status` refuses `approved` while the page has open threads (not resolved, not deleted, with or without a passage): 400 with `{"error": "...", "open_threads": <n>}`, checked under the page row lock it already takes. Rejected, In review and Draft are not blocked.
- The status menu shows that error as a toast with the count and opens the Comments tab.
- A page already Approved or Rejected still accepts threads, and a new thread leaves its status alone (design call: reopening a decision is a status change someone makes on purpose).

### Page versions

Applying or removing a mark changes `description_html`, and the description endpoint queues `track_page_version`, which keeps 20 versions per page: each new thread would push a real edit out of history. `track_page_version` (`bgtasks/page_version_task.py`) therefore compares the HTML with `data-comment-thread-id` spans unwrapped; a save that differs only by marks creates no version, a save with a real edit still does (design call, upstream patch). `page_transaction` needs no change: it only reads mentions and embeds.

### Data

Fork tables (`plane.majelan.pages`), migration `majelan/0004`:

- `PageCommentThread` (`majelan_page_comment_threads`): `page` (FK `db.Page`, cascade), `project`, `workspace`, `quote` (text at creation, capped), `resolved_at`, `resolved_by`, plus `BaseModel` fields (`created_by` is the author, soft delete).
- `PageComment` (`majelan_page_comments`): `thread` (FK, cascade), `comment_html`, `comment_stripped`, `edited_at`, plus `BaseModel` fields. HTML is sanitized the way work item comments are.

Routes (session API, `majelan/app/urls.py`), under `workspaces/<slug>/projects/<project_id>/pages/<page_id>/`:

- `comment-threads/` GET (all threads with their comments), POST (`{"quote", "comment_html"}`).
- `comment-threads/<thread_id>/` PATCH (`{"resolved": bool}`), DELETE.
- `comment-threads/<thread_id>/comments/` POST; `.../comments/<comment_id>/` PATCH, DELETE.

The comment composer is the web's existing `LiteTextEditor`, with mentions searched among the page's project members.

## Rollout

An unknown mark makes y-tiptap drop the whole text node it sits on (`createTextNodesFromYText` deletes the `Y.XmlText`), and that deletion syncs to everyone. A browser tab still on the old bundle that opens a commented page would erase the commented text. So two releases:

1. Release N: the mark in both schemas, no way to create one.
2. Release N+1, at least a day later: the Comments tab, the button, the API, the notifications and the Slack messages.

The migration ships with N+1 and is applied only with the user's explicit go.

## Tests

- Editor: the mark round-trips HTML and Yjs with the server schema (`getAllDocumentFormatsFromDocumentEditorBinaryData` keeps the text and the mark); overlapping marks survive.
- API: permissions per role, private page and archived page; resolve rights; notification recipients (mention, reply, new thread, private page, guest, actor excluded, deduplication); the Approved gate; no `EmailNotificationLog` rows.
- Web: types and lint as the fork's gate.

## Docs

- `docs/fork/page-comments.md` (a guide like `page-status.md`), a bullet in `docs/fork/README.md` with this spec's link, `docs/fork/upstream-patches.md` for every upstream file touched (editor extensions, navigation pane, notification views, cards and email task, status menu), the Approved rule in `docs/fork/page-status.md`, and the Slack app setup (scopes, `MX_SLACK_BOT_TOKEN`) in the guide and in plane-infrastructure's docs.

## Left to the builder

- The decoration plugin's design, the highlight colours (theme tokens), the bubble menu placement.
- The refetch interval, the quote cap, the toast wording.
- How the mark range is kept between selection and submit (a ProseMirror mapping or a temporary decoration).
