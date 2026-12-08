# Page status drives its work item: design

## Intent

A team writes the plan or the spec of a work item as a Plane page, then waits for a decision before anyone implements it. In Community Edition a page has no status and no link to a work item ("Link pages" is a paid feature), so people move the work item by hand and forget to. The work item should follow its page the way it follows its pull request with the fork's GitHub integration: written, in review, approved or rejected, and the work item's state changes on its own.

Example: work item PROJ-12 asks for a plan. Someone writes the page "PROJ-12 Migration plan", sets it to In review when it is ready, and the team approves or rejects it. PROJ-12 goes from In Progress to the project's review state, then to Done or Cancelled. The plan page cites PROJ-13 to PROJ-20, the work items it plans; they must not move.

## Goals

- A status on every project page, chosen in the page header: Draft, In review, Approved or Rejected. A page starts in Draft.
- A work item key in the page title (PROJ-12) makes the page that work item's page: its status moves the work item's state.
- A key cited in the page body only links the page to that work item.
- A Pages section on the work item lists the pages that cite it, with their status, and marks the pages whose title names it.
- Each project can choose which state each status moves its work items to; defaults work with Plane's default states.

## Non-goals

- A review flow on pages (reviewers, required approvals).
- Work item embeds or mentions in the page editor.
- Linking work items of another project than the page's.
- A manual "link page" picker on the work item.

## Anti-goals

- A key cited in a page body moves a work item.
- A work item goes back to an earlier state, apart from the one back move below.
- History shows a bot: the person who changed the status, or the title, is the author of the state change.

## Approaches

How the page signals its progress (chosen by the user):

1. A status menu on the page (chosen). One click, and it fits any kind of page.
2. A review flow on pages, like pull request reviews. Closer to GitHub, but pages would need reviewers, review requests and approval counts, a lot to build for a team that decides in meetings.
3. Reuse lock and archive (locked = in review, archived = approved). Nothing to add to the page, but it gives two upstream features a meaning they do not have, and it cannot say "rejected".

How links between pages and work items are kept (builder's call):

1. Computed when needed (chosen). The status change reads the keys in the page title; the work item's Pages section searches the pages of its project for its key. The only write hook is the title change. Links cannot go stale, and duplicates, deletions and body edits need no code.
2. A stored link table, written on every title and body save, duplicate and delete. Faster reads, but four upstream write paths to patch and a table to keep in step with them.

## Behavior

### Status

- Values: `draft`, `in_review`, `approved`, `rejected`. Stored in a fork table, one row per page, written on the first change; a page without a row is in `draft`.
- `GET` and `PATCH /api/workspaces/<slug>/projects/<project_id>/pages/<page_id>/status/` (`{"status": "in_review"}`). Both answer `{"status": ..., "work_items": [...]}`, where `work_items` are the work items the title designates (`id`, `project_id`, `sequence_id`, `name`, `state_id`).
- Who: project admins and members who can see the page (a public page, or a private page they own). Guests get 403, like the Development section.
- A locked page can change status: the lock protects the content, and approving a page is often the moment it gets locked. An archived page cannot (400).

### Which work items a page drives

- Keys are read from the title with the GitHub integration's key rule (`find_keys`) and resolved with `resolve_keys`, which also accepts the previous tracker's keys.
- Only work items of the page's projects count. A key of another project in the title is ignored.
- Several pages can name the same work item; each of them drives it, and the forward-only rule settles the order. The body text is the `description_html` the live server stores on every save.

### State mapping

| Status    | Default state             |
| --------- | ------------------------- |
| Draft     | the first Started state   |
| In review | no change                 |
| Approved  | the first Completed state |
| Rejected  | the first Cancelled state |

"First" is the lowest position in Project settings > States. A project overrides any row, or sets it to "no change", in Project settings > Page status (admins). The mapping is stored in its own fork table, apart from the GitHub settings: it works whether or not the GitHub module is configured. API: `GET` and `PATCH /api/workspaces/<slug>/projects/<project_id>/page-status/`, `PATCH` for admins only, with the GitHub settings' validation (known statuses only, state ids of the project or null).

### Moves

Moves go through the GitHub integration's `advance`, refactored to take the mapping, the allowed back moves, the actor and an opt-in cancel rule as parameters. The GitHub calls keep their arguments and their behavior.

- Forward only: states compare by group (Triage, Backlog, Unstarted, Started, Completed), then by position in the group.
- One back move: a page whose stored status goes from In review to Draft moves its work items out of the In review state to the Draft state, so a page sent back for rework shows on the work item. Only that status change passes the back move; a title change and any other status change move forward only, so a new Draft page naming a work item in review leaves it in review.
- A Cancelled target closes any work item that is not completed or cancelled (a rejected page). Only the page path turns this rule on (`cancel_open`); for GitHub events a cancelled state stays out of reach, as today.
- Completed and cancelled work items never move otherwise: approving a page then rejecting it leaves its work item done.
- The actor is the person who made the change. The state change gets its history row and Plane's notifications, through the same `track_as` the GitHub integration uses.

### When moves happen

- Status change: every work item the title names moves to the state mapped to the new status. Setting the status a page already has moves nothing.
- Title change, at page creation or rename (the live server saves titles through the same page update route, with the editor's session): keys new in the title move their work items to the state of the page's current status. A key removed from the title moves nothing back.
- Duplicate: the copy keeps the title's keys ("(Copy)" is appended) and starts in Draft. Duplicating moves nothing; the copy moves its work items when its status changes or its title gains a key.
- Body edits never move anything.
- A failed move never fails the page save: the title hook logs the error and the save goes through.

### Pages section on the work item

- `GET /api/workspaces/<slug>/projects/<project_id>/issues/<issue_id>/pages/`: pages of the work item's project whose title or body contains the work item's key (or its previous tracker key), visible to the reader (public, or private and owned by the reader), archived ones included. Each entry: `id`, `name`, `status`, `drives` (the key is in the title). Pages that drive the work item come first.
- The key match uses `find_keys` on the title and the stored body HTML, so PROJ-12 does not match PROJ-123.

### Web

- Page header: a status menu before the lock control. Read-only (a label) when the user cannot edit the page or the page is archived; hidden when the status route answers an error. Next to it, the keys of the work items the page drives, as links to them.
- Work item, full page and peek view: a Pages section after Development, hidden when no page cites the work item. Each row: the page name as a link, its status, and a marker on the pages that drive the work item.
- Project settings > Execution > Page status, admins only: one row per status with a state picker that can be cleared ("no change"). Each change is a `PATCH`, rolled back with a toast on error.
- Strings in English and French, like the rest of the fork.

### Data

One migration, `majelan/0003`, creates the two tables (page status, project mapping) and changes no existing data, plus its `majelan:` line in `migrations_lockfile.txt`.

### Upstream patches

Each gets its line in `docs/fork/upstream-patches.md`:

- `apps/api/plane/app/views/page/base.py`: `PageViewSet.create` and `partial_update` call the fork's title hook after a successful save.
- `apps/web/components/pages/header/actions.tsx`: the status menu.
- `packages/types/src/index.ts`: re-exports the fork's page status types.
- `packages/i18n/src/locales/{en,fr}/page.json` and `work-item.json`: the strings of the status menu and the Pages section.
- `apps/web/components/issues/issue-detail-widgets/issue-detail-widget-collapsibles.tsx`: the Pages section.
- The settings tab, through the same files as the GitHub tab: `packages/types/src/settings.ts`, `packages/constants/src/settings/project.ts`, `apps/web/components/settings/project/sidebar/item-icon.tsx`, `apps/web/app/routes/core.ts` and the locale files.

## Testing

- The GitHub automation tests stay green after the `advance` refactor.
- Page automation, with the database: each status moves the title's work items to its mapped state; In review moves nothing by default; Rejected cancels an open work item and leaves a done one; Draft after In review moves back; a new Draft page naming a work item in review leaves it there; GitHub events mapped to a cancelled state still move nothing; body keys and keys of other projects move nothing; a rename adding a key moves that work item to the current status's state; the history row names the user.
- Routes: guests get 403, another user's private page answers 404, an archived page refuses a status change, the mapping `PATCH` validates like the GitHub one, the Pages section lists body and title citations with `drives`.
- Web: type check and lint of `apps/web`.

## Left to the builder

- Icons, colors of the status badges and exact layout, following the Development section and the page header's existing controls.
- Module layout inside `apps/api/plane/majelan/` and `apps/web/components/majelan/`.
