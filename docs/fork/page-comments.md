# Page comments

Select a passage of a project page and open a thread on it, the way Notion comments work. Plane Community Edition has no page comments (they are a paid feature upstream). The people on a page can ask questions and settle points on a passage, and the page shows what is still open.

## Using it

- Select some text. The bubble menu shows a Comment button (`Mod-Alt-M` does the same). Empty selections and code blocks offer none.
- Or comment a whole block: its ⠿ menu has a Comment entry, absent for blocks without text (an image, a divider) and code blocks.
- The page side pane opens on the Comments tab with the quote and a composer. Submitting creates the thread and highlights the passage.
- Reply, resolve and reopen from the thread. Edit or delete your own comments from the comment's menu. Deleting a thread's first comment deletes the thread, and its passage becomes plain text.
- Mention people with `@`, as in work item comments. The picker lists the project's members.
- The tab lists open threads in document order, then "Passage removed" (threads whose text was deleted; they can still be answered and resolved), then a collapsed Resolved section. Clicking a highlight opens its thread, clicking a thread scrolls to its passage.
- Open threads are highlighted in the text, the active one stronger. Resolved threads are plain text.
- `?paneTab=comments&thread=<id>` opens the pane on a thread. Notifications and Slack messages link to it.
- New threads from other people arrive with the page. Replies show up when the window regains focus, and every 30 seconds while the Comments tab is open.

## Who can do what

| Action                                 | Who                                                 |
| -------------------------------------- | --------------------------------------------------- |
| See threads and comments               | Anyone who can see the page                         |
| Open a thread, reply, edit own comment | Project admins and members                          |
| Delete a comment                       | Its author, project admins                          |
| Resolve or reopen a thread             | The thread's author, the page owner, project admins |
| Delete a thread                        | Its author, project admins                          |

- Guests only read: opening a thread writes a mark into the page, and guests open pages read-only.
- A locked page shows no Comment button, because its editor is read-only. Its existing threads can still be answered and resolved; a new thread can only be opened through the API.
- An archived page is read-only for comments: no new thread, reply, edit, delete or resolve.

## Approving a page

A page with open threads (not resolved, with or without a passage) cannot be set to Approved. The status menu shows a toast with the count and opens the Comments tab. Rejected, In review and Draft are not blocked. A page that is already Approved or Rejected still accepts threads, and a new thread leaves its status alone. See [page-status.md](page-status.md).

## Notifications

Plane notifications only; there is no email for page comments. One notification per person per comment, the first reason wins:

1. You are mentioned in the comment (on an edit, only new mentions).
2. Someone replied in a thread where you wrote an earlier comment.
3. Someone opened a thread on a page you own.

The author of the comment is never notified. Only people who can open the page are: a private page notifies nobody but its owner, and a guest is notified only when the project sets `guest_view_all_features` and the page is public. The inbox shows the page name, the reason and the quote, and opens the page on the thread.

## Slack direct messages

Each person mentioned in a comment also gets a Slack direct message, from an app of ours: "<author> mentioned you on <page>", the quote, the comment as plain text (cut at 500 characters) and an "Open the thread" button. It goes to the same people as the Plane mention notification, so never to someone who cannot open the page. Replies and new threads send no Slack message.

Plane finds the Slack user by the Plane account's email (`users.lookupByEmail`), so the two emails must match. No match, no message. The answer is cached for a day, a miss for an hour. A Slack error is logged and never undoes the comment or its Plane notification. User text is escaped, so a comment cannot ping `@channel` or forge a link.

### Setting up the Slack app

Slack is off until a token is set. A Slack workspace admin does the install:

1. Create a Slack app in the workspace with the bot scopes `chat:write` and `users:read.email`.
2. Install it and copy the bot token (`xoxb-...`).
3. Store it as the secret that plane-infrastructure maps to `MX_SLACK_BOT_TOKEN` on the api and worker pods (see its README), then restart them. The code reads the variable on each call, and a pod that has no token sends nothing.

## How it works

- Anchoring. The passage carries an invisible TipTap mark `pageComment` with a `threadId`, stored in the page's Yjs document, so the highlight follows the text through edits, cut and paste. Threads can overlap on the same text. The mark carries no style: the web app highlights the open threads of this page from the thread list, so a thread id that is not this page's (a duplicated page, pasted text), a resolved thread or a deleted one shows as plain text.
- Resolving, replying and deleting never touch the page text. Creating a thread applies the mark after the API answers.
- Versions. A save that differs from the stored page only by comment marks creates no page version, so threads do not push real edits out of the 20 kept versions (`track_page_version`, see [upstream-patches.md](upstream-patches.md)).
- Data. `PageCommentThread` and `PageComment` in the fork app (`apps/api/plane/majelan/pages/`), migration `majelan/0004`. The quote is capped at 500 characters. Comment HTML is sanitized as work item comments are.
- Routes, under `/api/workspaces/<slug>/projects/<project_id>/pages/<page_id>/`: `comment-threads/` (GET, POST), `comment-threads/<thread_id>/` (PATCH `{"resolved": bool}`, DELETE), `comment-threads/<thread_id>/comments/` (POST) and `comment-threads/<thread_id>/comments/<comment_id>/` (PATCH, DELETE).

## Two releases

A client that does not know the mark makes the editor drop the text node it sits on, and the deletion syncs to everyone. A browser tab still on an old bundle that opens a commented page would erase the commented text. So the feature ships in two fork releases:

1. Release N: the mark in the editor schemas (browser and live server), no way to create one.
2. Release N+1, at least a day later: the Comments tab, the button, the API, the notifications and the Slack messages. The migration `majelan/0004` ships with it and is applied only after an explicit go.

The live server must stay a fork build for the same reason (see [README.md](README.md)).

The design is in [the spec](../superpowers/specs/2026-12-09-page-comments-design.md).
