# Design: epics and initiatives in the majelanX fork

Status: draft, 2026-12-04. The user chose the approach and the data mapping. Items marked "my call" were settled by the author and are open to review.

## Intent

Our previous tracker grouped work in two levels above the work item: epics, and initiatives above the epics. An epic often gathered work items from several projects. Plane Community Edition has neither level: the `IssueType.is_epic` column exists but no API or screen uses it, and initiatives exist only as an upsell image. We want both, shaped the way Plane's paid edition shapes them, so that the official Plane SDK and MCP server work against our server without changes and our own data model stays close to what upstream may ship later.

## Goals

- An epic is a work item whose type is the project's "Epic" type (`IssueType.is_epic = True`). Its children are work items of the same project, through the existing `parent` field. Its page shows the children and their progress.
- An initiative is a workspace-level object. It groups projects and work items of any project and any type, epics included, and shows their combined progress.
- The v1 endpoints that plane-python-sdk v0.3.3 and plane-mcp-server v0.3.7 call for epics and initiatives answer with the shapes those clients expect (contract below).
- Web UI: create, list and open epics in a project; list, create, edit and open initiatives in the workspace sidebar; add and remove projects and work items.
- Bring the epics and initiatives of the imported history into this model (data reprise, below).

## Non-goals

- The v2 API (`/api/v2/...`) for initiatives and work item types. The MCP never calls it.
- Initiative comments, links, reactions, activity, updates: neither the SDK nor the MCP has them.
- Nested initiatives, or any level above the initiative.
- Plane's paid "workspace-governed" types (`states_owned_by_workspace`, workspace-owned work item types).
- Full PQL. Only the two expressions the MCP sends for epics (below).

## Anti-goals

- Allowing a parent in another project. This was approach 2, rejected: it patches the core of Plane in several places and departs from what the SDK expects.
- Migrations in `plane/db/migrations`, or upstream model changes.
- Any endpoint answering 402, or 400 with "upgrade your plan", for a feature we ship: the MCP reads that as "not available".
- Data-specific content (project keys, people, issue counts) in this public repository.

## Constraints

- Fork code lives in `apps/api/plane/majelan` with its own migrations, depending on the last upstream `db` migration of the base tag. Upstream files get one-line or near one-line patches, each listed in `docs/fork/README.md`.
- New files carry the majelanX copyright line and `SPDX-License-Identifier: AGPL-3.0-only`.
- Migrations are never applied without the user's explicit go-ahead.
- Depends on Phase 2 of `docs/fork/plan.md`: app registration in `INSTALLED_APPS` and URL include (not done yet), the v1 work item type endpoints (the MCP finds the Epic type through them), and the workspace and project `features` endpoints (the MCP checks them before every initiative call).
- Nothing reaches production before Phases 4 and 5 (fork images, CI, deployment through the plane-ce chart).

## Approaches considered

1. Plane paid edition shape (chosen). Epic = work item type with `is_epic`; initiatives = new workspace-level model with links to projects and work items. Same-project parent rule kept. Matches the SDK/MCP contract, adds new files only, apart from small upstream patches. Cost: a cross-project grouping lives in an initiative, not under an epic.
2. Cross-project parent. Let `parent` point to another project's work item. Closest to the old tracker and less code, but patches the parent check, the sub-issue lists and progress computation in upstream code, with conflicts at every upstream merge, and the SDK/MCP model stays unserved. Rejected by the user.

## Data model (new app `plane.majelan`)

Upstream models are reused as they are: `IssueType` (`is_epic`), `ProjectIssueType`, `Issue.type`, `Issue.parent`.

New models, all `BaseModel` (soft delete, audit fields), under the `majelan` app label:

- `Initiative`: `workspace` FK, `name`, `description` (JSON in the database; the v1 API serves it as read-only text taken from `description_stripped`, because plane-sdk 0.3.3 types it `str | None`), `description_html`, `description_stripped`, `description_binary`, `logo_props` (JSON, default `{}`), `start_date`, `end_date` (dates, `end_date >= start_date` when both set), `state` (one of `DRAFT`, `PLANNED`, `ACTIVE`, `COMPLETED`, `CLOSED`; default `DRAFT`, my call), `lead` FK to user (nullable), `archived_at`, `sort_order`.
- `InitiativeProject`: `initiative` FK, `project` FK; unique per pair among non-deleted rows.
- `InitiativeWorkItem`: `initiative` FK, `issue` FK; unique per pair among non-deleted rows. One table for epics and other work items: the SDK states that `/epics/` and `/work-items/` under an initiative share one implementation.
- `InitiativeLabel`: `workspace` FK, `name` (unique per workspace among non-deleted rows), `description`, `color`, `sort_order`.
- `InitiativeLabelAssociation`: `initiative` FK, `label` FK; unique per pair.

A work item may belong to several initiatives (my call: nothing in the contract forbids it, and it costs nothing).

The Epic type: one `IssueType` per project, named exactly `Epic`, `is_epic=True`, linked to that project only through `ProjectIssueType`, created when epics are turned on for the project (my call: `IssueType` is workspace-scoped, and a single shared row would let a rename or property change in one project hit all of them). The name matters: the MCP finds the epic type by exact name and, when it finds none, creates a type without `is_epic`. The type endpoints from Phase 2 must therefore keep `is_epic=True` on a type named `Epic` that the server seeded, and the project features endpoint seeds it when it turns `epics` on.

Progress (initiative and epic): computed on read from the states of linked work items (and, for an epic, its children): counts per state group (`backlog`, `unstarted`, `started`, `completed`, `cancelled`) and a completion ratio. No stored aggregate. Returned as extra fields, which the SDK models accept (`extra="allow"`).

## API

### v1 (API key, `plane.api` style views, served with a trailing slash only, as the SDK always sends one)

Feature flags (shared with Phase 2):

- `GET/PATCH /api/v1/workspaces/{slug}/features/`: `initiatives: true` always (my call: the feature is always on in our instance; a PATCH setting it to false gets a 400 with a plain message, never "upgrade your plan").
- `GET/PATCH /api/v1/workspaces/{slug}/projects/{pid}/features/`: `epics` reflects whether the project has the Epic type linked; PATCH `epics: true` seeds and links it. PATCH `epics: false` succeeds only when the project has no epic left; otherwise a plain 400 asks to convert or delete the epics first (my call: the only alternative paths would orphan or silently convert data).
- Turning epics on or off is admin-only everywhere: the project features PATCH, and creating or deleting the `Epic` type through `/projects/{pid}/work-item-types/` (workspace admins who are project members count, as upstream).

Epics (`plane/api/epics.py` in the SDK):

| Method | Path | Notes |
|---|---|---|
| GET, POST | `/projects/{pid}/epics/` | list = v1 paginated envelope of work items whose type `is_epic`; create = a work item with the project's Epic type. Write fields `state_id`, `parent_id`, `assignee_ids`, `label_ids`; read fields `state`, `parent`, `assignees`, `labels`. |
| GET, PATCH, DELETE | `/projects/{pid}/epics/{eid}/` | 404 when the work item is not an epic. An epic's `parent_id` cannot be an epic (400). DELETE keeps the children: they are un-parented first. |
| GET | `/projects/{pid}/epics/{eid}/issues/` | paginated children (`parent = eid`), `EpicIssue` shape (adds `type_id`, `last_activity_at`). |
| POST | `/projects/{pid}/epics/{eid}/issues/` | `{work_item_ids}`; sets `parent`; returns a bare array. A work item from another project, an epic, or the epic itself gets a 400, and nothing is linked. |

Initiatives (`plane/api/initiatives/*` in the SDK), all under `/api/v1/workspaces/{slug}/`:

| Method | Path | Response |
|---|---|---|
| GET, POST | `initiatives/` | paginated envelope / `Initiative` |
| GET, PATCH, DELETE | `initiatives/{iid}/` | `Initiative` / 204 |
| GET, POST, DELETE | `initiatives/{iid}/projects/` | paginated `Project[]` / bare `Project[]` / 204 |
| GET, POST, DELETE | `initiatives/{iid}/work-items/` | paginated work items, 20 per page by default / bare array of every requested id / 204 |
| GET, POST, DELETE | `initiatives/{iid}/epics/` | same table as `work-items/`, deprecated in the SDK, served anyway; POST accepts only epics (400 otherwise) and GET lists only epics |
| GET, POST | `initiatives/labels/` | paginated / `InitiativeLabel` |
| GET, PATCH, DELETE | `initiatives/labels/{lid}/` | `InitiativeLabel` / 204 |
| GET, POST, DELETE | `initiatives/{iid}/labels/` | paginated / bare array / 204 |

Details the clients depend on:

- Every list above uses the full v1 paginated envelope with all of `total_count`, `next_cursor`, `prev_cursor`, `next_page_results`, `prev_page_results`, `count`, `total_pages`, `total_results`, plus `results`. The MCP rejects a response missing one. This differs from the bare arrays of the type and property lists in `docs/fork/api-contract.md`.
- Link removal is a DELETE with a JSON body (`{project_ids}`, `{work_item_ids}`, `{epic_ids}`, `{label_ids}`). Removing ids that are not linked returns 204: the MCP's `manage_workitems` always sends the DELETE before the POST.
- POST of links returns every requested object, already-linked ones included, without error.
- `Initiative` always carries `logo_props` (`{}` when empty), `workspace`, `id`, `name`. v1 uses `lead` (user id), dates as `YYYY-MM-DD`.
- `initiatives/labels/` routes before `initiatives/{iid}/`.
- Initiative project and work item links accept only objects of the same workspace; work items must belong to a project the caller is a member of. Permissions follow the workspace role: members and admins write, guests read (my call, matching upstream's module and cycle rules). Reads are filtered per caller: an initiative's work items, projects and progress counts only include projects the caller can see, so the same initiative can show different numbers to different people (my call: the alternative leaks titles and counts from private projects).

PQL (upstream patch): `plane/api/views/issue.py` rejects any `pql` parameter with a 400. The MCP lists epics with `pql='type = "<type id>"'` and an epic's children with `pql='childOf("KEY-12")'`. The fork parses exactly these two forms (and their combination with `AND`) and turns them into queryset filters; anything else keeps upstream's 400. Patch: one call into `plane.majelan` at the start of the list view.

### App endpoints for the web (session auth)

The web app already sends epic requests through `IssueService(EIssueServiceType.EPICS)`, which calls `/api/workspaces/{slug}/projects/{pid}/epics/...` in place of `.../issues/...` (`epics/`, `epics-detail/`, `v2/epics/`, sub-issues, relations, activity). None of these exist in the backend. The fork serves them by subclassing the upstream issue views with the queryset narrowed to epic types, under its own URL module. Initiatives get their own app endpoints (`/api/workspaces/{slug}/initiatives/...`) for the web, mirroring the v1 ones.

In the web app, epics stay out of the normal work item lists and layouts and live in the Epics tab (my call, matching the paid edition and upstream's archive view, which already filters `type__is_epic=False`). That filter is an upstream patch to the app issue list querysets; the builder lists each touched view in `docs/fork/README.md`. The v1 API lists (`/api/v1/.../work-items/`) are left as upstream serves them, epics included: API consumers (MCP, GitHub sync, scripts) keep seeing every work item and use `pql` or `type` to narrow (my call: no silent change for API clients).

## Web UI

What CE has: the epic detail store and peek view (`store/issue/issue-details/*` with `EIssueServiceType.EPICS`), the "epics" navigation key, an empty state image, and a stub `CreateUpdateEpicModal` that renders nothing. No epic list page, no initiative screen.

Screens to add, in new files where possible, wired in with small patches:

- Project: an "Epics" tab (list layout with progress per epic), the epic create/edit modal (fill the stub), a type switch in the work item modal to turn an item into an epic and back when the project has epics on.
- Project settings: an Epics switch for admins, under Features > Epics and in the features step of the new-project modal, calling the project features endpoint (my call: the spec had no web way to turn epics on, and a project imported from Jira needs one).
- Epic page: reuse the work item detail page in epic mode; children list with progress.
- Work item page: a read-only "Initiatives" line listing the initiatives that hold the item, with add/remove.
- Workspace sidebar: "Initiatives" entry. List (name, state, lead, dates, progress, labels), filter by state and label. Detail page: description editor, properties (state, lead, dates, labels), tabs for projects and work items (with epics first), progress. Create/edit modal.
- Remove the paid-edition upsells for epics and initiatives that these screens replace.

Text sketch of the initiative page:

```
Initiatives / Mobile app relaunch                 [ACTIVE v] [lead v] [Jan 5 -> Mar 30] [labels]
Description ...........................................................
Progress  ███████░░░  68%   12 done · 4 in progress · 2 todo
[Work items (18)]  [Projects (3)]
  Epic  APP-4   Onboarding redesign        In progress   ██████░░
        API-91  Token refresh endpoint     Done
        WEB-12  Landing page copy          Todo
  [+ Add work items]
```

## Data reprise from the previous tracker

The import already in production put every work item in its project and kept, for items whose former parent sat in another project, a "former parent" line in the description and a `relates_to` relation. Epic items are recognisable by their imported type label and their external id.

The reprise is a one-off script run inside the API pod (same approach as the import), kept outside this public repository with the import scripts. It:

1. turns on epics in every project that had epics, and gives each former epic the Epic type;
2. creates the initiatives and their labels and links projects and work items according to the mapping below;
3. keeps the `relates_to` relations and the description line (no destructive step), and is idempotent through `external_id`/`external_source` on initiatives (my call: add these two columns to `Initiative` for that purpose).

Mapping (decided by the user, 2026-12-04): the former tracker had initiatives above epics, and epics whose children span several projects. Plane initiatives are flat, so:

- each epic of the project that held the cross-project epics becomes a Plane initiative of the same name, linking the epic itself (Epic-typed in its project), its children in every project, and the projects they belong to;
- each former initiative becomes an `InitiativeLabel` of the same name, put on the initiatives made from its epics;
- epics of the other projects only get the Epic type: their children were already in the same project and kept their `parent` at import;
- epics without any child still get their initiative, so the mapping stays uniform.

## Delivery order

1. Phase 2 prerequisites, built as the first part of this work (nobody else is building them): app registration and URL include, the v1 work item type endpoints, the features endpoints. Properties and worklogs, the rest of Phase 2, stay a separate plan.
2. Backend: models and migration, v1 epic and initiative endpoints, PQL subset, app endpoints, tests (unit, plus SDK v0.3.3 contract tests run against a test server).
3. Web: epics, then initiatives.
4. Phases 4 and 5: images, CI, deployment.
5. Data reprise script, run once after deployment, with the user's go-ahead.

## Left to the builder

- Serializer reuse versus copies for `Epic`/`EpicIssue` (upstream `IssueSerializer` already outputs `is_epic` on the API side).
- Exact progress fields and their names.
- Query performance of progress on large initiatives (annotate in one query or prefetch).
- Which upstream list views need the epic exclusion, after reading them.
