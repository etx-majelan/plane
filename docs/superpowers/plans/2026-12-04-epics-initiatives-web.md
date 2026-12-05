# Epics and initiatives: web implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let people create, list and open epics in a project, and list, create, edit and open initiatives in the workspace, from the Plane web app of the fork.

**Architecture:** Backend: session-auth app endpoints in `plane.majelan.app` (its own URL module, included from `plane/app/urls` and `plane/app/urls/asset`-level include for attachments). Epic routes answer in upstream *app* shapes because existing web stores parse them; initiative, features and epic-progress routes reuse the v1 views with session authentication, because only new web code reads them. Frontend: new files under `apps/web` (services, one MobX store, pages, components), wired in with small patches to navigation, routes, the sidebar and the work item sidebar.

**Tech Stack:** Django 5.2 + DRF, pytest + pytest-django; React Router 7 (`ssr: false`), MobX, TypeScript, `@plane/ui`, `@plane/i18n`, oxlint and oxfmt.

**Spec:** `docs/superpowers/specs/2026-12-04-epics-initiatives-design.md` (sections "App endpoints for the web" and "Web UI"). Backend plan this builds on: `docs/superpowers/plans/2026-12-04-epics-initiatives-backend.md`.

**Branch:** `feat/epics-initiatives-web`, stacked on `feat/epics-initiatives-backend` (PR #4). Open as a draft PR based on that branch. No migration in this plan.

## Global Constraints

- Everything in the backend plan's Global Constraints still holds (license header, no file in `plane/db/migrations`, every upstream file touched listed in `docs/fork/README.md` "Patches to upstream files" in the same commit, commit style, no 402 / "upgrade your plan").
- New TS/TSX files start with:
  ```
  /**
   * Copyright (c) 2026-present majelanX and contributors
   * SPDX-License-Identifier: AGPL-3.0-only
   * See the LICENSE file for details.
   */
  ```
- Session routes live under `/api/workspaces/<str:slug>/...` with a trailing slash, as upstream app routes.
- No test runner is added to `apps/web`. Frontend tasks are checked by typecheck, lint, format and the manual click-through of Task 10.
- Strings go in `packages/i18n/src/locales/<lang>/*.json`, `en` and `fr` (other locales fall back to `en`). Never touch `packages/i18n/locales` (a symlink, shown as deleted by the container's git). Never `git add -A` / `commit -a`: add paths explicitly.
- The container's PostToolUse hook runs prettier on every edited `.ts/.tsx/.json`; the repo formats with oxfmt. After editing, run oxfmt on the touched files and check `git diff` for unrelated reformatting before each commit.
- Epics are hidden from the normal work item lists and live in the Epics tab; search and relation pickers keep returning them.

### Running checks

- Backend: as in the backend plan (`docker compose -f docker-compose-test.yml run --rm api-tests pytest <args>` through `run-on auto`, then `down -v`).
- Frontend, once per session: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane && pnpm install --frozen-lockfile'`. Then:
  - types: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane && pnpm turbo run check:types --filter=web'` (expect exit 0);
  - lint: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane/apps/web && pnpm check:lint'` (expect no new error);
  - format: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane && pnpm exec oxfmt <touched files>'`, then `git diff`.

## Review Focus

1. The web calls an epic route nobody serves (404 in the peek view, a silent empty widget). Task 2's parametrised test calls every route of the table below with an epic id.
2. An epic opened through a narrowed epic route with a plain work item id must answer 404, and the normal work item lists must not return epics, while an epic subclass of the same view still does. Tests in Task 2 and Task 3, both directions.
3. Deleting an epic from the web must keep its children (un-parented), as v1 does. Test in Task 2.
4. A member without access to a private project must not see its work items or counts through the session initiative routes either. Test in Task 1.
5. Epic history: the web filters activity with `activity_type=epic-property` / `epic-comment`; if upstream rows never match, the epic page shows an empty history without error. Test in Task 2.

---

### Task 0: Baseline

- [ ] **Step 1:** Run the full backend suite on the branch head (`pytest plane/tests -q`, plus `uv run --with plane-sdk==0.3.3 pytest plane/tests/contract/sdk`). Expected: same result as recorded on PR #4 (1896 passed, 1 skipped) plus the tests added since; record the numbers in the PR description of this branch. A failure here is fixed on `feat/epics-initiatives-backend` first, then this branch is rebased on it.

### Task 1: Session routes for features, initiatives and epic progress

**Files:**
- Create: `apps/api/plane/majelan/app/__init__.py`, `apps/api/plane/majelan/app/session.py`, `apps/api/plane/majelan/app/urls.py`
- Modify: `apps/api/plane/app/urls/__init__.py` (append the fork URL module, one line), `apps/api/plane/majelan/api/initiatives.py` (the `work_item` filter), `docs/fork/README.md`
- Test: `apps/api/plane/tests/contract/app/majelan/test_session_routes.py`

**Interfaces:**
- Consumes: the v1 views of `plane/majelan/api/*.py` and their `urlpatterns` names.
- Produces, all under `/api/workspaces/<slug>/`, same methods, payloads and responses as their v1 twin:
  - `features/`, `projects/<pid>/features/`
  - `projects/<pid>/epics-progress/` (GET only: the v1 epic list, paginated `EpicSerializer` with `progress`)
  - `initiatives/`, `initiatives/labels/`, `initiatives/labels/<label_id>/`, `initiatives/<initiative_id>/`, and its `projects/`, `work-items/`, `epics/`, `labels/`
  - `GET initiatives/?work_item=<uuid>` (v1 and session): only initiatives linking that work item.

- [ ] **Step 1: Write the failing tests.** With `session_client` (member of the workspace and project): each route above answers 200 (or 201 for POST) with the v1 shape; with an unauthenticated client, 401; a session member not in a private project gets no work item of it in `initiatives/<id>/work-items/` and no count of it in `progress` (copy the v1 visibility test); `?work_item=<id>` returns exactly the initiatives that link it, and none for an item the caller cannot see.
- [ ] **Step 2: Run, expect 404s.**
- [ ] **Step 3: Implement `SessionMixin` in `session.py`:** `authentication_classes = [BaseSessionAuthentication]` and `get_throttles()` returning the app `BaseAPIView` throttles (the v1 `ApiKeyRateThrottle` is keyed on the API key). `urls.py` builds each route from the v1 view class with `type(name, (SessionMixin, View), {})` or explicit subclasses; keep `body_key` / `epics_only` kwargs on `initiatives/<id>/epics/`. Add the `work_item` filter to the v1 list view (filter through `InitiativeWorkItem`, restricted to `visible_issues`).
- [ ] **Step 4: Run, expect PASS**, plus `pytest plane/tests/contract/api/majelan -q`.
- [ ] **Step 5: Commit** `feat: serve features, initiatives and epic progress to the web session`.

### Task 2: Epic routes in upstream app shapes

**Files:**
- Create: `apps/api/plane/majelan/app/epics.py`
- Modify: `apps/api/plane/majelan/app/urls.py`, the upstream assets URL module that serves `/api/assets/v2/workspaces/<slug>/projects/<pid>/issues/<id>/attachments/` (append one epic route, one-line include), `docs/fork/README.md`
- Test: `apps/api/plane/tests/contract/app/majelan/test_epic_routes.py`

**Interfaces:**
- Consumes: Task 3's `EXCLUDE_EPICS` class attribute (Task 3 may land first; if not, this task adds the attribute with default `True` and Task 3 applies it), `plane.majelan.epic_type.get_epic_type`, the un-parenting used by `EpicDetailEndpoint.delete`.
- Produces: P = `/api/workspaces/<slug>/projects/<pid>`

  | Method | Path | Served by |
  |---|---|---|
  | GET, POST | `P/epics/` | `IssueViewSet` subclass, epics only; create sets the project's Epic type, 400 when epics are off |
  | GET | `P/epics-detail/`, `P/v2/epics/`, `P/epics/list/` | subclasses of `IssueDetailEndpoint`, `IssuePaginatedViewSet`, `IssueListEndpoint`, epics only |
  | GET, PATCH, DELETE | `P/epics/<pk>/` | `IssueViewSet` subclass, epics only (404 for a plain item); delete keeps children un-parented |
  | GET | `P/epics/<issue_id>/history/` | `IssueActivityEndpoint` |
  | GET, POST, PATCH, DELETE | `P/epics/<issue_id>/comments/`, `.../<pk>/` | `IssueCommentViewSet` |
  | GET, POST, DELETE | `P/epics/<issue_id>/reactions/`, `.../<reaction_code>/` | `IssueReactionViewSet` |
  | GET, POST | `P/epics/<issue_id>/issue-relation/`; DELETE `.../<pk>/` | `IssueRelationViewSet` (check the web's DELETE path against upstream's `remove-relation/`) |
  | GET, POST | `P/epics/<issue_id>/issues/` | `SubIssuesEndpoint` |
  | GET, POST, PATCH, DELETE | `P/epics/<issue_id>/links/`, `.../<pk>/` | `IssueLinkViewSet` |
  | GET, POST, DELETE | `P/epics/<issue_id>/subscribe/` | `IssueSubscriberViewSet` |
  | GET, POST, DELETE | `P/epics/<pk>/archive/` | `IssueArchiveViewSet` |
  | GET | `P/epics/<work_item_id>/description-versions/`, `.../<pk>/` | `WorkItemDescriptionVersionEndpoint` |
  | GET, POST, PATCH, DELETE | `/api/assets/v2/workspaces/<slug>/projects/<pid>/epics/<issue_id>/attachments/`, `.../<pk>/` | `IssueAttachmentV2Endpoint` |

  URL kwarg names must match the upstream view's (`pk`, `issue_id`, `work_item_id`), copy them from `plane/app/urls/issue.py`. Read the exact paths and methods from `apps/web/services/issue/*.service.ts` with `EIssueServiceType.EPICS` before writing the table into code; if a path differs from the table, the web wins.

- [ ] **Step 1: Write the failing tests.** One test parametrised over every row: called with an epic id by a project member, the response is not 404/405. Narrowed rows (`epics/`, `epics-detail/`, `v2/epics/`, `epics/list/`, `epics/<pk>/`) with a plain work item id: 404 for detail, absent from lists. `POST P/epics/` creates an item whose `type` is the Epic type; with epics off, 400 without "upgrade". `DELETE P/epics/<pk>/` leaves its children existing with `parent=None`. `GET P/epics/<id>/history/?activity_type=epic-property` after a PATCH of the epic's name returns that change (if upstream records the activity under another `activity_type`, map the epic filter values to the upstream ones in the subclass, and test that).
- [ ] **Step 2: Run, expect 404s.**
- [ ] **Step 3: Implement** the subclasses in `epics.py` (queryset narrowed with `type__is_epic=True` and `EXCLUDE_EPICS = False`) and the routes in `urls.py`.
- [ ] **Step 4: Run, expect PASS**, plus `pytest plane/tests/contract/app -q` (no new failure).
- [ ] **Step 5: Commit** `feat: serve the web's epic routes`.

### Task 3: Keep epics out of the work item lists, and switch an item's type

**Files:**
- Modify: `apps/api/plane/app/views/issue/base.py` (and any other view this step finds), `apps/api/plane/majelan/app/urls.py`, `docs/fork/README.md`
- Create: `apps/api/plane/majelan/app/issue_type.py`
- Test: `apps/api/plane/tests/contract/app/majelan/test_epic_exclusion.py`, `apps/api/plane/tests/contract/app/majelan/test_issue_type_switch.py`

**Interfaces:**
- Produces: class attribute `EXCLUDE_EPICS = True` on the patched upstream views, applied in their queryset as `Q(type__isnull=True) | Q(type__is_epic=False)` only when the attribute is true (Task 2 subclasses set it to `False`).
- Produces: `PATCH P/issues/<issue_id>/type/` with body `{"is_epic": bool}` → 200 with `{"id", "type_id", "is_epic"}`.

- [ ] **Step 1: Write the failing tests.** Project `issues/`, `issues-detail/`, `v2/issues/`, `issues/list/`, and the cycle, module and workspace-view issue lists do not return an epic of the project; `search-issues` and the relation picker still do. Type switch: to epic sets the Epic type; refused with 400 when epics are off, when the item's parent is an epic, or when it has an epic child; back to work item clears the type; a guest gets 403; the change shows in the item's history.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.** One-line queryset patches guarded by `EXCLUDE_EPICS` in each upstream list view listed by the tests (list them in `docs/fork/README.md`). The type switch view reuses the parent/child rules the v1 epic endpoints enforce (import them, do not rewrite them) and records activity the way `plane/majelan/api/epics.py::track` does.
- [ ] **Step 4: Run, expect PASS**, plus `pytest plane/tests/contract/app plane/tests/contract/api -q` and the SDK contract tests.
- [ ] **Step 5: Commit** `feat: hide epics from work item lists and let the web switch types`.

### Task 4: Web data layer

**Files:**
- Create: `apps/web/services/majelan/features.service.ts`, `apps/web/services/majelan/initiative.service.ts`, `apps/web/services/majelan/epic.service.ts`, `apps/web/store/majelan/initiative.store.ts`, `apps/web/hooks/store/use-initiatives.ts`, `apps/web/hooks/use-project-epics.ts`, `packages/types/src/majelan/initiative.ts` (exported from `packages/types/src/index.ts`)
- Modify: `apps/web/store/root.store.ts` (type, constructor, `resetOnSignOut`)

**Interfaces (TypeScript):**
- `TInitiativeState = "DRAFT" | "PLANNED" | "ACTIVE" | "COMPLETED" | "CLOSED"`; `TProgress = { total, backlog, unstarted, started, completed, cancelled: number; completion: number }`; `TInitiative` = the v1 `InitiativeSerializer` fields (`id, workspace, name, description_html, logo_props, start_date, end_date, state, lead, labels, progress, sort_order, created_at, updated_at`; check the serializer for the exact list); `TInitiativeLabel = { id, name, description, color, sort_order }`.
- `FeaturesService.getProjectFeatures(slug, projectId)` / `updateProjectFeatures(slug, projectId, data: Partial<{ epics: boolean }>)`.
- `EpicService.listWithProgress(slug, projectId): Promise<(TIssue & { progress: TProgress })[]>` (follows `next_cursor` until done) and `switchType(slug, projectId, issueId, isEpic: boolean)`.
- `InitiativeService`: `list(slug, params?: { work_item?: string })`, `retrieve`, `create`, `update`, `destroy`, `listLabels`, `createLabel`, `setLabels`, `listProjects/addProjects/removeProjects`, `listWorkItems/addWorkItems/removeWorkItems` (bodies as the v1 contract: `project_ids`, `work_item_ids`, `label_ids`).
- `InitiativeStore`: `initiativeMap: Record<string, TInitiative>`, `labelMap`, `fetchInitiatives(slug)`, `fetchInitiative(slug, id)`, `createInitiative`, `updateInitiative`, `deleteInitiative`, `fetchLabels`, `getInitiativeById(id)`, `workspaceInitiativeIds` (computed, sorted by `sort_order`). Hook: `useInitiatives()`.
- `useProjectEpics(slug, projectId) → { isEnabled: boolean | undefined; setEnabled(v: boolean): Promise<void> }` (SWR on the features route).

- [ ] **Step 1:** Write the files following `services/sticky.service.ts`, `store/global-view.store.ts` and `hooks/store/use-global-view.ts`.
- [ ] **Step 2:** Types, lint and format checks pass.
- [ ] **Step 3: Commit** `feat: add the web services and store for epics and initiatives`.

### Task 5: Epics tab, epics page and the project toggle

**Files:**
- Create: `apps/web/app/(all)/[workspaceSlug]/(projects)/projects/(detail)/[projectId]/epics/(list)/{layout,header,page}.tsx`, `apps/web/components/majelan/epics/epic-list.tsx`, `apps/web/components/majelan/progress-bar.tsx`
- Modify: `apps/web/app/routes/core.ts` (or `extended.ts`, if `mergeRoutes` can nest under the project layout), `apps/web/components/navigation/use-navigation-items.ts`, `apps/web/components/workspace/sidebar/project-navigation.tsx`, `apps/web/components/project/settings/features-list.tsx`, `apps/web/components/issues/issue-layouts/empty-states/project-epic.tsx`, i18n `en`/`fr`

**Interfaces:** Consumes `useProjectEpics`, `EpicService.listWithProgress`. Produces `ProgressBar({ progress: TProgress })` (Task 8 reuses it).

- [ ] **Step 1:** Tab `epics` in both navigation lists, `shouldRender: isEnabled === true`, placed after Work items. Route `:workspaceSlug/projects/:projectId/epics` (copy the views block of `core.ts`).
- [ ] **Step 2:** Page: one row per epic (identifier, name, state, assignee avatars, `ProgressBar` with `completed/total`), sorted by `sequence_id`; a row opens the work item page `/{slug}/browse/{KEY-N}/` (the browse page already handles epics). Header button "New epic" opens `CreateUpdateEpicModal` (Task 6). Empty state: fill `ProjectEpicsEmptyState` with the unused `app/assets/empty-state/epics/*.webp` and a "New epic" call to action.
- [ ] **Step 3:** Project settings → Features: an "Epics" switch, enabled for project admins only, calling `setEnabled`; on the 400 the API returns when disabling a project that still has epics, show the API message in a toast.
- [ ] **Step 4:** Checks pass. **Commit** `feat: add the epics tab and toggle to projects`.

### Task 6: Epic modal and type switch

**Files:**
- Modify: `apps/web/components/epic-modal/modal.tsx`, `apps/web/components/issues/issue-type-switcher.tsx`, i18n `en`/`fr`

- [ ] **Step 1:** `CreateUpdateEpicModal` keeps its props (`EpicModalProps`) and renders the existing `CreateUpdateIssueModal` in a mode that sends the create to `POST P/epics/` (through `IssueService(EIssueServiceType.EPICS)`) and the update to `PATCH P/epics/<id>/`; pass the minimum prop needed through `issue-modal/base.tsx` (keep that patch to a few lines and list it in `docs/fork/README.md`). After create, the epics page list refreshes (SWR key or callback).
- [ ] **Step 2:** `IssueTypeSwitcher`: when `useProjectEpics(...).isEnabled`, the identifier becomes a dropdown "Work item / Epic" for members (read-only for guests) calling `EpicService.switchType`; the API's 400 message is shown in a toast; after success the item reloads in its new mode.
- [ ] **Step 3:** Checks pass. **Commit** `feat: create epics and switch work item types from the web`.

### Task 7: Initiatives list, sidebar entry and create/edit modal

**Files:**
- Create: `apps/web/app/(all)/[workspaceSlug]/(projects)/initiatives/{layout,header,page}.tsx`, `apps/web/components/majelan/initiatives/{list,list-filters,modal,state-dropdown,label-select}.tsx`
- Modify: `packages/constants/src/workspace.ts` (item in `WORKSPACE_SIDEBAR_STATIC_PINNED_NAVIGATION_ITEMS_LINKS`), `apps/web/components/workspace/sidebar/helper.tsx` (icon), `apps/web/app/routes/core.ts`, `apps/web/components/workspace/billing/comparison/plans.tsx` (drop the Epics and Initiatives rows), i18n `en`/`fr`

- [ ] **Step 1:** Sidebar item `initiatives` → `/{slug}/initiatives/`, for members and guests.
- [ ] **Step 2:** List: name, state, lead, dates, `ProgressBar`, labels; filters by state and label, kept in the URL query; "New initiative" (members and admins).
- [ ] **Step 3:** Modal for create and edit: name (required), description (the same rich text editor the cycle/module modals use, sending `description_html`), state (default `DRAFT`), lead (workspace member dropdown), start and end dates (end not before start, checked in the form as well as by the API), labels (select existing, create a new one inline).
- [ ] **Step 4:** Checks pass. **Commit** `feat: add the initiatives list and modal`.

### Task 8: Initiative page

**Files:**
- Create: `apps/web/app/(all)/[workspaceSlug]/(projects)/initiatives/[initiativeId]/page.tsx`, `apps/web/components/majelan/initiatives/{detail,work-items-tab,projects-tab}.tsx`
- Modify: `apps/web/app/routes/core.ts`

- [ ] **Step 1:** Header with state, lead, dates, labels editable in place (members), delete with confirmation. Description editor saving `description_html`. Progress line: `ProgressBar` plus "N done · N in progress · N todo".
- [ ] **Step 2:** Tab "Work items": epics first, then the rest, each with type badge, identifier, name, state; "Add work items" opens the existing workspace issue search modal (`ExistingIssuesListModal` or the closest workspace-wide one) and calls `addWorkItems`; a row action removes it. Tab "Projects": linked projects with add (project dropdown) and remove.
- [ ] **Step 3:** Guests see everything read-only.
- [ ] **Step 4:** Checks pass. **Commit** `feat: add the initiative page`.

### Task 9: "Initiatives" row on the work item

**Files:**
- Create: `apps/web/components/majelan/initiatives/work-item-initiatives.tsx`
- Modify: `apps/web/components/issues/issue-detail/sidebar-sections.tsx` (one row, covers the full page and the peek view)

- [ ] **Step 1:** A `SidebarPropertyListItem` "Initiatives" listing the initiatives from `InitiativeService.list(slug, { work_item: issueId })` as links to their pages; members get a dropdown to add the item to an initiative and a remove button per chip (`addWorkItems` / `removeWorkItems`).
- [ ] **Step 2:** Checks pass. **Commit** `feat: show a work item's initiatives`.

### Task 10: Click-through, docs and PR

- [ ] **Step 1:** Run the stack locally (API from the test compose with a seeded workspace, web with `pnpm dev`, or the `run` skill) and walk through: turn epics on in a project; create an epic; open it, add two children, see progress on the epics page; check the epic is absent from the Work items list; switch a work item to epic and back; create an initiative with a label, add a project and the epic and one plain item, see progress; see the initiative on the work item's sidebar; delete the epic and check its children remain. Note each screen that fails and fix it in the owning task's files before going on. If the stack cannot run, say so in the PR and list what was not clicked.
- [ ] **Step 2:** Docs: `docs/fork/README.md` patches list complete; `docs/fork/plan.md` status line and the Phase 3 epics/initiatives items; the spec's "my call" for the project Epics switch (added by this plan: the spec had no web way to turn epics on).
- [ ] **Step 3:** Full backend suite and the SDK contract tests, types, lint. Push, open a draft PR based on `feat/epics-initiatives-backend`.
