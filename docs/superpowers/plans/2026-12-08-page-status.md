# Page status drives its work item: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Draft / In review / Approved / Rejected status on project pages that moves the work items named in the page title, a Pages section on the work item, and a per-project state mapping.

**Architecture:** A new `plane.majelan.pages` package (two models, the page automation, three session views) reuses the GitHub integration's key rules and its `advance`, refactored to take the mapping, back moves, actor and a page-only cancel rule as parameters. Links are computed on read; no upstream save path is patched. The web gets a status menu in the page header, a Pages section after Development and a Project settings tab, built on the GitHub module's components.

**Tech Stack:** Django 5.2 / DRF (apps/api), React + MobX + SWR (apps/web), `@makeplane/propel`, `@plane/i18n`.

**Spec:** `docs/superpowers/specs/2026-12-08-page-status-design.md`

## Global Constraints

- Statuses: `draft`, `in_review`, `approved`, `rejected`; a page without a stored row is `draft`.
- Default mapping: draft -> first `started` state, in_review -> none, approved -> first `completed`, rejected -> first `cancelled` ("first" = lowest `sequence`).
- Only a status change moves work items; a status equal to the stored one moves nothing; titles, duplicates and bodies never move anything.
- The one back move: stored status `in_review` -> `draft`, from the state mapped to `in_review` (none mapped = no back move).
- Page path only (`cancel_open=True`): a cancelled target closes items that are not completed or cancelled; completed items never move.
- Actor of every page-driven move = `request.user` (history row through `track_as`).
- Routes (session, `/api/workspaces/<slug>/`): `projects/<id>/pages/<page_id>/status/` GET/PATCH, `projects/<id>/issues/<issue_id>/pages/` GET, `projects/<id>/page-status/` GET/PATCH (PATCH admins). Guests 403.
- Migration `majelan/0003_page_status` creates two tables, changes no data; `migrations_lockfile.txt` -> `majelan: 0003_page_status`.
- Files: copyright header `Copyright (c) 2026-present majelanX and contributors` on new files; English comments, 1-3 lines.
- Strings in en and fr.

## Review Focus

1. A key that is a prefix of another (PROJ-12 vs PROJ-123) in a body must not list the page on PROJ-12's Pages section.
2. A private page of another user must stay invisible: 404 on the status route, absent from the Pages section.
3. A deleted state left in the stored mapping must not break GET or moves (target lookup returns None -> no move).
4. A page shared by two projects: a key of either project moves its item, keys of a third project do not.
5. Re-sending the current status (double click, two tabs) must not re-cancel a reopened item.

Pins: (1) `test_pages_section_ignores_longer_keys` in Task 3; (2) `test_private_page_of_another_user` in Task 3; (3) `test_deleted_mapped_state_moves_nothing` in Task 2; (4) `test_title_keys_of_page_projects_only` in Task 2; (5) `test_same_status_moves_nothing` in Task 2.

---

### Task 1: `advance` takes the mapping, back moves, actor and cancel rule

**Files:**
- Modify: `apps/api/plane/majelan/github/automation.py` (`may_move`, `advance`)
- Test: `apps/api/plane/tests/unit/majelan/github/test_automation.py`

**Interfaces:**
- Produces: `advance(issue_ids: Iterable, event: str, mapping=effective_mapping, back_from: dict[str, str] = BACK_FROM, actor: User | None = None, cancel_open: bool = False) -> list` where `mapping` is a callable `project -> dict[str, str | None]`; `actor=None` keeps the bot. `may_move(current, target, back_from_id, cancel_open=False) -> bool`. `_first_state_id(project, group)` stays as is and is imported by Task 2.

- [ ] **Step 1: Write the failing tests**

```python
def test_actor_authors_the_move(project, states, create_user, celery_eager):
    issue = make_issue(project, states["backlog"])
    assert advance([issue.id], "opened", actor=create_user) == [issue.id]
    assert IssueActivity.objects.filter(issue=issue, field="state").latest("created_at").actor == create_user

def test_custom_mapping_and_back_from(project, states):
    review = make_state(project, "started", states["started"].sequence + 1)
    issue = make_issue(project, review)
    mapping = lambda p: {"draft": str(states["started"].id), "in_review": str(review.id)}
    assert advance([issue.id], "draft", mapping=mapping, back_from={}) == []
    assert advance([issue.id], "draft", mapping=mapping, back_from={"draft": "in_review"}) == [issue.id]

def test_cancel_open_closes_open_items_only(project, states):
    open_issue, done = make_issue(project, states["started"]), make_issue(project, states["completed"])
    mapping = lambda p: {"rejected": str(states["cancelled"].id)}
    assert advance([open_issue.id, done.id], "rejected", mapping=mapping, cancel_open=True) == [open_issue.id]

def test_cancel_open_keeps_completed_items(project, states):
    later = make_state(project, "completed", states["completed"].sequence + 1)
    issue = make_issue(project, states["completed"])
    mapping = lambda p: {"approved": str(later.id)}
    assert advance([issue.id], "approved", mapping=mapping, cancel_open=True) == []

def test_github_event_mapped_to_cancelled_moves_nothing(project, states):
    map_events(project, merged=str(states["cancelled"].id))
    assert advance([make_issue(project, states["started"]).id], "merged") == []
```

- [ ] **Step 2: Run them and see them fail** — `pytest plane/tests/unit/majelan/github/test_automation.py` (Mac test stack, see Task 6). Expected: TypeError on the new keyword arguments; the last test passes already.

- [ ] **Step 3: Implement.** `may_move`: with `cancel_open`, a `completed` current never moves and a `cancelled` target accepts any current outside `completed`/`cancelled`; otherwise unchanged. `advance`: per project, `m = mapping(issue.project)`, target = `State.objects.filter(project=..., id=m.get(event)).first()` when set, back state id = `m.get(back_from[event])` when `event in back_from`; author = `actor or bot_user()` (bot created lazily as today). `target_state` keeps its signature. Docstring states the page rules of `cancel_open`.

- [ ] **Step 4: Run the whole GitHub test folder** — `pytest plane/tests/unit/majelan/github plane/tests/contract/app/majelan/test_github_endpoints.py`. Expected: all pass.

- [ ] **Step 5: Commit** `refactor(github): let advance take a mapping, back moves, an actor and the page cancel rule`.

### Task 2: page status models, migration and automation

**Files:**
- Create: `apps/api/plane/majelan/pages/__init__.py`, `pages/models.py`, `pages/automation.py`, `apps/api/plane/majelan/migrations/0003_page_status.py`
- Modify: `apps/api/plane/majelan/models.py` (re-export `plane.majelan.pages.models`, like the GitHub line), `apps/api/migrations_lockfile.txt` (or wherever `majelan: 0002_github` lives)
- Test: `apps/api/plane/tests/unit/majelan/pages/__init__.py`, `pages/conftest.py` (re-export the GitHub conftest's `project`, `states`, `other_project`, `celery_eager`), `pages/test_automation.py`

**Interfaces:**
- Consumes: Task 1 `advance`, `_first_state_id`; `find_keys`, `resolve_keys` from `github/keys.py`.
- Produces:
  - `PageStatus(BaseModel)`: `page = OneToOneField("db.Page", related_name="majelan_status", CASCADE)`, `status = CharField(max_length=16, choices=PageStatus.Status, default="draft")`, `db_table = "majelan_page_statuses"`; `PageStatus.Status` TextChoices DRAFT, IN_REVIEW, APPROVED, REJECTED.
  - `PageStatusSettings(BaseModel)`: `project = OneToOneField("db.Project", related_name="majelan_page_status_settings", CASCADE)`, `state_mapping = JSONField(default=dict)`, `db_table = "majelan_page_status_settings"`.
  - `pages/automation.py`: `STATUSES = tuple(PageStatus.Status.values)`, `default_mapping(project) -> dict[str, str | None]`, `effective_mapping(project) -> dict[str, str | None]`, `page_status(page) -> str`, `title_work_items(page) -> list[Issue]` (resolved title keys whose `project_id` is one of the page's projects, in title order), `set_status(page, status: str, actor) -> list` (ids moved).

- [ ] **Step 1: Write the failing tests** in `test_automation.py`, with helpers `make_page(project, name, owner, body="<p></p>")` (creates `Page` + `ProjectPage`) and `make_issue`/`make_state` copied from the GitHub tests. Tests and their assertions:
  - `test_default_mapping`: `{"draft": started, "in_review": None, "approved": completed, "rejected": cancelled}` (ids as str).
  - `test_status_moves_title_items`: page "MJP-1 plan" (issue in backlog): `set_status(page, "approved", user) == [issue.id]`, issue state = completed; `page_status(page) == "approved"`.
  - `test_in_review_moves_nothing_by_default`: `set_status(page, "in_review", user) == []`, status stored.
  - `test_rejected_cancels_open_and_keeps_done`: open -> cancelled; approve then reject leaves the item completed.
  - `test_back_move_only_from_in_review`: mapping `in_review` = a "Waiting review" started state after started; draft->in_review moves to it; in_review->draft moves back to started; approved->draft moves nothing.
  - `test_back_move_needs_a_review_state`: default mapping, item in started: in_review then draft -> `[]` both times.
  - `test_same_status_moves_nothing`: rejected twice, item reopened in between -> second call returns `[]`, item stays open.
  - `test_body_keys_move_nothing`: body cites MJP-2 -> unchanged.
  - `test_title_keys_of_page_projects_only`: page in MJP and OTH; title "MJP-1 OTH-1 FRN-1" moves the first two only.
  - `test_deleted_mapped_state_moves_nothing`: mapping points to a soft-deleted state -> `[]`, no error.
  - `test_history_names_the_user` (celery_eager): latest state `IssueActivity.actor == user`.

- [ ] **Step 2: Generate the migration** — `python manage.py makemigrations majelan --name page_status` in the test container; add the copyright header like `0002_github.py`; update the lockfile line. Expected: one file creating the two tables only.

- [ ] **Step 3: Run the tests and see them fail** (ImportError on `plane.majelan.pages.automation`).

- [ ] **Step 4: Implement `pages/automation.py`.** `set_status` in one `transaction.atomic()`: read the stored status (`draft` without a row), return `[]` when equal, `update_or_create` the row, then `advance([i.id for i in title_work_items(page)], status, mapping=effective_mapping, back_from={"draft": "in_review"} if old == "in_review" else {}, actor=actor, cancel_open=True)`. `effective_mapping` merges the stored `state_mapping` over the defaults for known statuses, as the GitHub one does.

- [ ] **Step 5: Run the tests** — `pytest plane/tests/unit/majelan/pages`. Expected: all pass.

- [ ] **Step 6: Commit** `feat(api): store a page status that moves the work items named in its title`.

### Task 3: session routes

**Files:**
- Create: `apps/api/plane/majelan/pages/views.py`
- Modify: `apps/api/plane/majelan/github/views.py` (extract the mapping validation), `apps/api/plane/majelan/app/urls.py`
- Test: `apps/api/plane/tests/contract/app/majelan/test_page_status_endpoints.py`

**Interfaces:**
- Consumes: Task 2 automation and models.
- Produces:
  - `github/views.py`: `validate_state_mapping(project, mapping, keys, label: str) -> str | None` (error text or None; GitHub passes `EVENTS, "automation events"` so its message is unchanged: `"state_mapping maps automation events to state ids or null"`; pages pass `STATUSES, "page statuses"`).
  - `PageStatusEndpoint` GET/PATCH -> `{"status": str, "work_items": [{"id", "project_id", "sequence_id", "name", "state_id"}]}`; PATCH body `{"status": ...}`: unknown -> 400, archived page -> 400, else `set_status(page, status, request.user)`.
  - `IssuePagesEndpoint` GET -> `[{"id", "name", "status", "drives"}]`, drives first then by name.
  - `PageStatusSettingsEndpoint` GET (admin, member) / PATCH (admin) -> `{"state_mapping": {...}}`.
  - URL names `page-status`, `issue-pages`, `page-status-settings`, paths from Global Constraints.
- Visible page = in the route's project (`projects__id=project_id`, live `ProjectPage`, as `PageViewSet` filters), `access=0` or `owned_by=request.user`; otherwise 404.
- Pages section: candidates in the issue's project, visible, archived included, name or `description_html` `icontains` one of the issue's keys (`<IDENT>-<seq>`, plus `external_id` when `external_source == "jira"`); kept when the key is in `find_keys(name)` (drives) or `find_keys(description_html)`.

- [ ] **Step 1: Write the failing tests** (session client = project admin from the root conftest; `client_for` from the GitHub endpoint tests for member/guest/other users):
  - `test_status_get_and_patch`: GET -> draft + the title's work item; PATCH approved -> 200, item completed, body echoes.
  - `test_guest_gets_403` on all three routes.
  - `test_private_page_of_another_user`: status GET -> 404; absent from the Pages section.
  - `test_archived_page_refuses_status`: PATCH -> 400; locked page -> 200.
  - `test_unknown_status_is_400`.
  - `test_mapping_patch_validates`: member PATCH -> 403; `{"state_mapping": {"merged": None}}` -> 400; foreign project state -> 400; valid -> 200 and GET reflects it.
  - `test_pages_section_lists_citations`: title page `drives: True` first, body page `drives: False`, status shown.
  - `test_pages_section_ignores_longer_keys`: body "MJP-10" is not listed for MJP-1.
  - `test_rename_moves_nothing`: PATCH the upstream page route with name "MJP-1 plan" -> item state unchanged.

- [ ] **Step 2: Run and see them fail** (404 on the new routes).
- [ ] **Step 3: Implement** the views (`BaseAPIView`, `allow_permission([ROLE.ADMIN, ROLE.MEMBER])` / `([ROLE.ADMIN])`) and the URLs; switch `ProjectSettingsEndpoint.patch` to `validate_state_mapping`.
- [ ] **Step 4: Run** the new file and `test_github_endpoints.py`. Expected: all pass.
- [ ] **Step 5: Commit** `feat(api): serve page status, the work item's pages and the status mapping`.

### Task 4: web

**Files:**
- Create: `packages/types/src/majelan/page-status.ts`, `apps/web/services/majelan/page-status.service.ts`, `apps/web/components/majelan/pages/status-control.tsx`, `apps/web/components/majelan/pages/work-item-pages-panel.tsx`, `apps/web/components/majelan/pages/project-settings.tsx`, `apps/web/components/majelan/state-mapping-list.tsx`, route `apps/web/app/(all)/[workspaceSlug]/(settings)/settings/projects/[projectId]/features/page-status/{page,header}.tsx`
- Modify: `packages/types/src/index.ts`, `apps/web/components/pages/header/actions.tsx`, `apps/web/components/issues/issue-detail-widgets/issue-detail-widget-collapsibles.tsx`, `apps/web/components/majelan/github/project-settings.tsx` (use `StateMappingList`), `packages/types/src/settings.ts`, `packages/constants/src/settings/project.ts`, `apps/web/components/settings/project/sidebar/item-icon.tsx`, `apps/web/app/routes/core.ts`, `packages/i18n/src/locales/{en,fr}/{page,work-item,project-settings}.json`

**Interfaces:**
- Consumes: Task 3 JSON.
- Produces: types `TPageStatus`, `TPageStatusWorkItem`, `TPageStatusDetail`, `TWorkItemPage`, `TPageStatusSettings`; `PageStatusService` (`getStatus`, `updateStatus`, `getWorkItemPages`, `getSettings`, `updateSettings`) with SWR keys `pageStatusKey(pageId)`, `workItemPagesKey(issueId)`, `pageStatusSettingsKey(projectId)` and the GitHub service's `rethrow` shape; `StateMappingList<K extends string>({ projectId, keys, mapping, onChange, label(key), hint(key), noChangeLabel })` holding the list markup now in the GitHub settings; settings key `page_status`, href `/features/page-status`, admins only, in Execution after `github`.

- [ ] **Step 1: Status control** — `PageStatusControl({ page })` before `PageLockControl`: `projectId` from `useParams` (render nothing without it, or on SWR error); `Menu`/`MenuTrigger`/`MenuItem` from `@makeplane/propel/components/menu` when `page.canCurrentUserEditPage && !page.archived_at`, a label otherwise; then each driven work item as a link `generateWorkItemLink(...)` labelled `<identifier>-<sequence_id>` (`getProjectIdentifierById`). A change calls `updateStatus` through SWR `mutate` with rollback and an error toast, then revalidates `workItemPagesKey` of each item.
- [ ] **Step 2: Pages section** — `WorkItemPagesPanel` after `WorkItemDevelopmentPanel`, same props; `EntityDetailWidgetSection`, hidden on error or empty list; rows: page link (`/<slug>/projects/<projectId>/pages/<id>`), status badge, a "title" marker when `drives`.
- [ ] **Step 3: Settings tab** — extract `StateMappingList` from the GitHub settings without changing its output, build `ProjectPageStatusSettings` on it, add the route and the tab.
- [ ] **Step 4: Strings** — `page.status.*` (menu label, four statuses, update_failed), `work_item_pages.*` (title, drives marker), `project_settings.page_status.*` (title, description, per-status label and hint, no_change, load_failed, update_failed), en and fr.
- [ ] **Step 5: Check** — `corepack pnpm turbo run check:types --filter=web` passes; `oxlint` on `apps/web` reports no new warning over the 412 baseline.
- [ ] **Step 6: Commit** `feat(web): page status menu, the work item's Pages section and the status mapping tab`.

### Task 5: docs

**Files:**
- Create: `docs/fork/page-status.md` (short guide: statuses, what moves, defaults, the INFRA example, shared review state with GitHub, Approved closes a plan item)
- Modify: `docs/fork/README.md` ("What the fork adds" + Documents), `docs/fork/upstream-patches.md` (each upstream file of Task 4, the new routes in the `urls/__init__.py` line, `index.ts` re-export, locales)

- [ ] **Step 1: Write**, then run the `humanizer` skill on the new prose.
- [ ] **Step 2: Commit** `docs(fork): document page status`.

### Task 6: verify, ship, deploy

- [ ] **Step 1: Full fork tests on the Mac stack** — push the branch, then on the Mac checkout `git fetch && git checkout feat/page-status`, `docker compose -f docker-compose-test.yml run --rm -T api-tests pytest --create-db plane/tests/unit/majelan plane/tests/contract/app/majelan plane/tests/contract/api/majelan`, back to `main`. Expected: all pass.
- [ ] **Step 2: Whole-branch review** by a fresh reviewer, fix findings.
- [ ] **Step 3: PR, merge, tag `v1.5.1-mx.6`** following the fork's release procedure.
- [ ] **Step 4: Deploy** after 05:30 UTC (RDS up): bump the image in plane-infrastructure, sync ArgoCD by hand (PreSync migration), check the migration and the pods.
- [ ] **Step 5: INFRA data** — create "Waiting review" (started, right after In Progress, sequence set by queryset update), map `in_review` to it, rename page 54a78c69-d97b-4072-9f37-5b910f33a676 to "INFRA-84 Specialized agents plan for Kiln", check its header shows INFRA-84.
