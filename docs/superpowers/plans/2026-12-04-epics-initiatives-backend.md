# Epics and initiatives: backend implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve epics and initiatives through the v1 API so that plane-python-sdk v0.3.3 and plane-mcp-server v0.3.7 work unchanged against the fork.

**Architecture:** Everything new lives in the `plane.majelan` Django app (models, migrations, serializers, views, URLs). Upstream files get registration patches only (`INSTALLED_APPS`, one URL include, one call in the v1 work item list view). Epics reuse upstream `Issue`, `IssueType` and `ProjectIssueType`; initiatives are new models.

**Tech Stack:** Django 5.2 + DRF as pinned in `apps/api/pyproject.toml`, PostgreSQL, pytest + pytest-django + factory-boy, plane-sdk 0.3.3 for contract tests.

**Spec:** `docs/superpowers/specs/2026-12-04-epics-initiatives-design.md`. Client contract details: `docs/fork/api-contract.md`.

**Out of this plan:** web app endpoints (session auth) and screens, the exclusion of epics from web work item lists (web plan, next); the data reprise script (kept outside this repository); images, CI, deployment (fork plan Phases 4 and 5).

## Global Constraints

- New files start with:
  ```
  # Copyright (c) 2026-present majelanX and contributors
  # SPDX-License-Identifier: AGPL-3.0-only
  # See the LICENSE file for details.
  ```
- Never add a file to `plane/db/migrations`. Migrations go in `plane/majelan/migrations`, the first one depending on `("db", "0125_reset_project_deploy_board_identity")`. Create them with `makemigrations majelan` (it also adds a `majelan:` line to `apps/api/migrations_lockfile.txt`, keep it). Never apply them to a real database.
- Every upstream file touched is listed in `docs/fork/README.md`, section "Patches to upstream files", in the same commit.
- v1 paths are served with a trailing slash (the SDK always adds one), under `workspaces/<str:slug>/...` like `plane/api/urls/*`.
- Views subclass `plane.api.views.base.BaseAPIView`. Lists of epics, initiatives, initiative links and labels return `self.paginate(...)` (full envelope: `total_count`, `next_cursor`, `prev_cursor`, `next_page_results`, `prev_page_results`, `count`, `total_pages`, `total_results`, `results`). Lists of work item types return a bare JSON array.
- No response is ever 402, and no 400 message contains "upgrade your plan".
- Initiative states: `DRAFT`, `PLANNED`, `ACTIVE`, `COMPLETED`, `CLOSED`, default `DRAFT`.
- The epic type is named exactly `Epic`, `is_epic=True`, one `IssueType` row per project.
- Commit messages: Conventional Commits with the scopes already in `git log` (`feat`, `fix`, `docs(fork)`, `chore`), English, ending with the `Co-Authored-By` trailer.
- Tests run in Docker on the Mac (see "Running tests" below), never against a shared database.

### Running tests

From the container: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane && docker compose -f docker-compose-test.yml run --rm api-tests pytest <args>'`, then `docker compose -f docker-compose-test.yml down -v`. Docker on the Mac needs the workarounds in `~/github/CLAUDE.md`, section "Docker on the Mac through run-on": build `plane-api-tests` from a copy of `apps/api/Dockerfile.dev` where the ghcr `uv` image is replaced by `astral/uv:0.12.21`, with a temporary `DOCKER_CONFIG`.

## Review Focus

1. A DELETE on an initiative link with ids that are not linked (or a missing body) must answer 204: the MCP sends DELETE before every POST. Test in Task 7.
2. A caller who is not a member of a private project must not see that project's work items, nor have them counted in progress, through any initiative endpoint. Test in Task 6 and Task 7.
3. Turning epics off in a project that still has epics must be refused and leave data untouched. Test in Task 1.
4. The MCP creating a type named `Epic` in a project where epics are off must not produce a second, non-epic `Epic` type. Test in Task 2.
5. An epic child or an initiative work item from another workspace must be refused with a 400, never linked. Test in Task 4 and Task 7.

---

### Task 1: `plane.majelan` app, feature flags and the Epic type

**Files:**
- Create: `apps/api/plane/majelan/apps.py`, `apps/api/plane/majelan/epic_type.py`, `apps/api/plane/majelan/api/__init__.py`, `apps/api/plane/majelan/api/urls.py`, `apps/api/plane/majelan/api/features.py`
- Modify: `apps/api/plane/settings/common.py` (`INSTALLED_APPS`: add `"plane.majelan"` after `"plane.authentication"`), `apps/api/plane/api/urls/__init__.py` (append `*majelan_patterns` from `plane.majelan.api.urls`), `docs/fork/README.md`
- Test: `apps/api/plane/tests/contract/api/majelan/__init__.py`, `apps/api/plane/tests/contract/api/majelan/conftest.py`, `apps/api/plane/tests/contract/api/majelan/test_features.py`, `apps/api/plane/tests/unit/majelan/test_epic_type.py`

**Interfaces:**
- Produces: `plane.majelan.epic_type.EPIC_TYPE_NAME = "Epic"`; `get_epic_type(project) -> IssueType | None` (the project's linked type with `is_epic=True`); `ensure_epic_type(project) -> IssueType` (creates `IssueType(workspace=project.workspace, name="Epic", is_epic=True)` plus `ProjectIssueType(project=project, issue_type=..., level=1)` when missing, returns the existing one otherwise); `epic_queryset(project) -> QuerySet[Issue]` (non-deleted issues of the project whose `type.is_epic` is true).
- Produces (test fixtures in `tests/contract/api/majelan/conftest.py`): `project` (a `ProjectFactory` in the `workspace` fixture, `create_user` as admin member), `state` (one per group: `states["backlog"]` … `states["cancelled"]`), `other_project` (same workspace, `create_user` not a member, `network=0` private).

- [ ] **Step 1: Write the failing tests**

`test_epic_type.py`: `test_ensure_epic_type_is_idempotent` (two calls return the same id, one `IssueType` named `Epic` with `is_epic`), `test_epic_type_is_per_project` (two projects of one workspace get two distinct rows), `test_get_epic_type_none_when_off`.

`test_features.py` (client: `api_key_client`):
- `test_workspace_features`: GET `/api/v1/workspaces/{slug}/features/` → 200, `initiatives is True`, `work_item_types is False`, `states_owned_by_workspace is False`.
- `test_workspace_features_cannot_disable_initiatives`: PATCH `{"initiatives": false}` → 400, `"upgrade your plan" not in response.content.decode().lower()`.
- `test_project_features_get`: `epics is False`, `work_item_types` equals `project.is_issue_type_enabled`, `modules`/`cycles`/`views`/`pages`/`intakes` equal `module_view`/`cycle_view`/`issue_views_view`/`page_view`/`intake_view`.
- `test_project_enable_epics`: PATCH `{"epics": true}` → 200, `epics is True`, `get_epic_type(project)` is not None, `project.is_issue_type_enabled` true.
- `test_project_disable_epics_refused_while_epics_exist`: enable, create an issue with the epic type, PATCH `{"epics": false}` → 400; epic type still linked, issue untouched.
- `test_project_disable_epics_when_none_left`: enable, PATCH `{"epics": false}` → 200, `epics is False`.
- `test_project_features_patch_toggles_flags`: PATCH `{"modules": true, "work_item_types": true}` → fields saved on `Project`.

- [ ] **Step 2: Run them, expect failures** (`ModuleNotFoundError: plane.majelan.epic_type`, 404 on the URLs)

Run: `pytest plane/tests/unit/majelan/test_epic_type.py plane/tests/contract/api/majelan/test_features.py -v`

- [ ] **Step 3: Implement**

`MajelanConfig(AppConfig)` with `name = "plane.majelan"`, `label = "majelan"`. `epic_type.py` as in Interfaces. `features.py`: `WorkspaceFeaturesEndpoint` (GET, PATCH; `WorkspaceEntityPermission`-style check: any active member reads, admin patches; constant body `{"project_grouping": false, "initiatives": true, "teams": false, "customers": false, "wiki": false, "pi": false, "work_item_types": false, "releases": false, "states_owned_by_workspace": false}`; PATCH with any key set to a value other than this constant → 400 `{"error": "<key> cannot be changed on this server"}`), `ProjectFeaturesEndpoint` (GET, PATCH; `ProjectEntityPermission`; `epics` ↔ `get_epic_type(project) is not None`; disabling deletes the `ProjectIssueType` link and soft-deletes the `IssueType` only when `epic_queryset(project)` is empty, else 400 `{"error": "Convert or delete this project's epics before turning epics off"}`; enabling epics also sets `is_issue_type_enabled=True`). Routes `workspaces/<str:slug>/features/` and `workspaces/<str:slug>/projects/<uuid:project_id>/features/`.

- [ ] **Step 4: Run the tests, expect PASS**, then the existing suite: `pytest plane/tests/unit plane/tests/contract/api -q` (no new failures).

- [ ] **Step 5: Add the two upstream patches to `docs/fork/README.md`** (settings `INSTALLED_APPS`, `plane/api/urls/__init__.py` include), **commit** `feat: add the majelan app with workspace and project feature flags`.

### Task 2: Project work item type endpoints

**Files:**
- Create: `apps/api/plane/majelan/api/work_item_types.py`, `apps/api/plane/majelan/api/serializers.py`
- Modify: `apps/api/plane/majelan/api/urls.py`
- Test: `apps/api/plane/tests/contract/api/majelan/test_work_item_types.py`

**Interfaces:**
- Consumes: `ensure_epic_type`, `get_epic_type`, `EPIC_TYPE_NAME` (Task 1).
- Produces: `WorkItemTypeSerializer` (fields `id, name, description, logo_props, is_epic, is_default, is_active, level, external_source, external_id, workspace, project_ids, created_at, updated_at, created_by, updated_by, deleted_at`; `project_ids` read from `ProjectIssueType`); routes `workspaces/<slug>/projects/<uuid:project_id>/work-item-types/` (GET bare array, POST) and `.../work-item-types/<uuid:type_id>/` (GET, PATCH, DELETE).

Workspace-level types and `import-work-item-types` are not served: workspace features report `work_item_types: false`, so the MCP stays on the project-level path.

- [ ] **Step 1: Write the failing tests**
- `test_list_is_bare_array_of_linked_types`: two linked types → `isinstance(resp.json(), list)` and two names.
- `test_create_type_links_it_to_project`: POST `{"name": "Bug"}` → 201, `is_epic is False`, `project_ids == [str(project.id)]`.
- `test_create_named_epic_turns_epics_on`: POST `{"name": "Epic"}` with epics off → 201, `is_epic is True`; a second POST `{"name": " Epic "}` returns the same `id`; exactly one `Epic` type linked.
- `test_cannot_unflag_or_rename_epic_type`: PATCH the epic type with `{"is_epic": false}` → 400; with `{"name": "Feature"}` → 400; `{"description": "x"}` → 200.
- `test_delete_epic_type_follows_disable_rule`: epics still present → 400; none → 204 and project features `epics is False`.
- `test_guest_cannot_create`: guest member (role 5) POST → 403.

- [ ] **Step 2: Run, expect 404s.** `pytest plane/tests/contract/api/majelan/test_work_item_types.py -v`
- [ ] **Step 3: Implement** the two views (`ProjectEntityPermission`; POST with stripped name `Epic` delegates to `ensure_epic_type`; other creates make an `IssueType` plus its `ProjectIssueType`; `is_epic` in a create body other than via the `Epic` name is ignored).
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat: serve project work item types for the SDK and MCP`.

### Task 3: Initiative models and migration

**Files:**
- Create: `apps/api/plane/majelan/models.py`, `apps/api/plane/majelan/migrations/__init__.py`, `apps/api/plane/majelan/migrations/0001_initial.py` (generated)
- Modify: `apps/api/migrations_lockfile.txt` (generated line), `docs/fork/README.md` (list the lockfile line as an upstream patch)
- Test: `apps/api/plane/tests/unit/majelan/test_models.py`

**Interfaces:**
- Produces, all subclasses of `plane.db.models.base.BaseModel`, `app_label = "majelan"`, `db_table` prefixed `majelan_`:
  - `Initiative`: `workspace` FK `db.Workspace` (`related_name="majelan_initiatives"`), `name` CharField(255), `description` JSONField(default=dict), `description_html` TextField(default="<p></p>"), `description_stripped` TextField(null), `description_binary` BinaryField(null), `logo_props` JSONField(default=dict), `start_date`/`end_date` DateField(null), `state` CharField(choices `InitiativeState`, default `"DRAFT"`), `lead` FK `db.User` (null, SET_NULL), `archived_at` DateTimeField(null), `sort_order` FloatField(default=65535), `external_source`/`external_id` CharField(255, null). Constraint `end_date >= start_date` when both set. Unique `(workspace, external_source, external_id)` among non-deleted rows when `external_id` is set.
  - `InitiativeProject` (`initiative`, `project`), `InitiativeWorkItem` (`initiative`, `issue` FK `db.Issue`), `InitiativeLabelAssociation` (`initiative`, `label`): each unique per pair where `deleted_at IS NULL`.
  - `InitiativeLabel`: `workspace` FK, `name` CharField(255) unique per workspace where `deleted_at IS NULL`, `description` TextField(blank), `color` CharField(255, blank), `sort_order` FloatField(default=65535).
  - `InitiativeState(models.TextChoices)` with the five states.

- [ ] **Step 1: Write the failing tests**: `test_end_before_start_rejected` (IntegrityError), `test_duplicate_live_link_rejected` and `test_relink_after_soft_delete_allowed` (for `InitiativeWorkItem`), `test_label_name_unique_per_workspace`.
- [ ] **Step 2: Run, expect ImportError.**
- [ ] **Step 3: Write the models**, then generate the migration: `docker compose -f docker-compose-test.yml run --rm api-tests python manage.py makemigrations majelan`. Check that `0001_initial.py` depends on `("db", "0125_reset_project_deploy_board_identity")` (edit the dependency if Django picked another `db` migration) and that `migrations_lockfile.txt` gained `majelan: 0001_initial` only.
- [ ] **Step 4: Run, expect PASS**; also `python manage.py makemigrations --check --dry-run` prints "No changes detected".
- [ ] **Step 5: Commit** `feat: add initiative models`.

### Task 4: v1 epic endpoints and progress

**Files:**
- Create: `apps/api/plane/majelan/progress.py`, `apps/api/plane/majelan/api/epics.py`
- Modify: `apps/api/plane/majelan/api/urls.py`, `apps/api/plane/majelan/api/serializers.py`
- Test: `apps/api/plane/tests/unit/majelan/test_progress.py`, `apps/api/plane/tests/contract/api/majelan/test_epics.py`

**Interfaces:**
- Consumes: `get_epic_type`, `epic_queryset` (Task 1).
- Produces: `progress(issues: QuerySet[Issue]) -> dict` returning `{"backlog": int, "unstarted": int, "started": int, "completed": int, "cancelled": int, "total": int, "completion": float}` where `completion = completed / (total - cancelled)` rounded to 4 places, `0.0` when the denominator is 0; counts exclude soft-deleted, archived and draft issues. One aggregate query (`Count` with `filter=Q(state__group=...)`).
- Produces: routes `workspaces/<slug>/projects/<uuid:project_id>/epics/` (GET, POST), `.../epics/<uuid:epic_id>/` (GET, PATCH, DELETE), `.../epics/<uuid:epic_id>/issues/` (GET, POST). Epic responses use upstream `plane.api.serializers.IssueSerializer` plus `progress` on detail and list items.

- [ ] **Step 1: Write the failing tests**

`test_progress.py`: 2 completed, 1 started, 1 cancelled → `completion == 0.6667`, `total == 4`; empty queryset → `completion == 0.0`.

`test_epics.py`:
- `test_create_epic_saves_sdk_write_fields`: epics on, POST `{"name": "E1", "state_id": s, "assignee_ids": [user.id], "label_ids": [l], "parent_id": p, "priority": "high"}` → 201, `type_id == str(get_epic_type(project).id)`, and the saved issue has `state_id == s`, assignees `[user.id]`, labels `[l]`, `parent_id == p`, `priority == "high"`. Same check for PATCH with `state_id` and `assignee_ids`.
- `test_create_epic_when_off_is_400`: epics off → 400 with a message naming the project features endpoint.
- `test_list_returns_only_epics_in_envelope`: one epic, one plain issue → `results` has one item, all eight envelope keys present.
- `test_detail_of_plain_issue_is_404`.
- `test_add_children_sets_parent_and_returns_bare_array`: POST `{"work_item_ids": [a, b]}` → 200 list of 2; both `parent_id == epic.id`; GET children → envelope with both, each with `type_id` and `last_activity_at` keys.
- `test_add_child_from_other_project_is_400`: nothing changes.
- `test_add_child_from_other_workspace_is_400`.
- `test_epic_detail_has_progress`.

- [ ] **Step 2: Run, expect failures.** `pytest plane/tests/unit/majelan/test_progress.py plane/tests/contract/api/majelan/test_epics.py -v`
- [ ] **Step 3: Implement.** The SDK writes `state_id`, `parent_id`, `assignee_ids`, `label_ids`; upstream v1 `IssueSerializer` reads `state`, `parent`, `assignees`, `labels` and silently ignores unknown keys. The view renames those four keys before validation (`_id` name wins when both are sent). Create and update then go through upstream `IssueSerializer` with `type_id` forced to the epic type, so activity, sequence ids and notifications behave like a work item create (call the same `issue_activity.delay` as `plane/api/views/issue.py` `IssueListCreateAPIEndpoint.post`). Permissions as upstream work items: `ProjectEntityPermission`.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat: serve epics through the v1 API`.

### Task 5: PQL subset on the v1 work item list

**Files:**
- Create: `apps/api/plane/majelan/pql.py`
- Modify: `apps/api/plane/api/views/issue.py` (`IssueListCreateAPIEndpoint.get`, before the `unsupported_filters` check), `docs/fork/README.md`
- Test: `apps/api/plane/tests/unit/majelan/test_pql.py`, `apps/api/plane/tests/contract/api/majelan/test_pql_list.py`

**Interfaces:**
- Produces: `parse_pql(expr: str, workspace_slug: str) -> Q` raising `PQLError(ValueError)` on anything else. Grammar, case-sensitive keywords, any whitespace between tokens: `term (AND term)*`, `term := 'type' '=' '"' uuid '"' | 'childOf' '(' '"' KEY '-' NUMBER '"' ')'`. `type = "x"` → `Q(type_id=x)`; `childOf("APP-12")` → `Q(parent__project__identifier="APP", parent__sequence_id=12, parent__workspace__slug=slug)`.
- Upstream patch: if `pql` is set and `filters` is not, call `parse_pql`; on success filter the list queryset with the returned `Q` and drop `pql` from `unsupported_filters`; on `PQLError` keep the upstream 400 unchanged.

- [ ] **Step 1: Write the failing tests**: unit tests for both forms, the `AND` combination, extra whitespace, a lowercase `childof` (error), `type = "not-a-uuid"` (error), `state = "x"` (error). Contract: `test_pql_type_lists_epics` and `test_pql_child_of_lists_children` through `GET /api/v1/workspaces/{slug}/projects/{pid}/work-items/?pql=...`; `test_unknown_pql_keeps_upstream_400`.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement** with a regex tokenizer, no `eval`, no dependency.
- [ ] **Step 4: Run these tests and the upstream issue suite: `pytest plane/tests/contract/api/test_issues.py plane/tests/contract/api/majelan -q`.**
- [ ] **Step 5: Add the patch to `docs/fork/README.md`, commit** `feat: accept the PQL forms the MCP sends for epics`.

### Task 6: Initiative CRUD

**Files:**
- Create: `apps/api/plane/majelan/api/initiatives.py`, `apps/api/plane/majelan/visibility.py`
- Modify: `apps/api/plane/majelan/api/urls.py`, `apps/api/plane/majelan/api/serializers.py`
- Test: `apps/api/plane/tests/contract/api/majelan/test_initiatives.py`

**Interfaces:**
- Consumes: models (Task 3), `progress` (Task 4).
- Produces: `visible_projects(user, workspace_slug) -> QuerySet[Project]` (projects of the workspace where the user is an active `ProjectMember`, the same rule as upstream `ProjectEntityPermission` for reads; public projects the user has not joined are excluded); `visible_issues(user, workspace_slug) -> QuerySet[Issue]` (issues of those projects, guests limited the way `guest_cannot_view_issue` limits them).
- Produces: `InitiativeSerializer` (fields `id, name, description, description_html, description_stripped, logo_props, start_date, end_date, state, lead, workspace, created_at, updated_at, deleted_at, archived_at, external_source, external_id`, plus read-only `progress`, `project_ids`, `label_ids` computed for the caller); routes `workspaces/<slug>/initiatives/` (GET, POST) and `workspaces/<slug>/initiatives/<uuid:initiative_id>/` (GET, PATCH, DELETE).

- [ ] **Step 1: Write the failing tests**
- `test_create_minimal`: POST `{"name": "I1"}` → 201, `state == "DRAFT"`, `logo_props == {}`, `workspace == str(workspace.id)`.
- `test_create_full`: `start_date "2027-01-05"`, `end_date "2027-03-30"`, `state "ACTIVE"`, `lead` a workspace member → echoed as sent.
- `test_end_before_start_is_400`, `test_unknown_state_is_400`, `test_lead_outside_workspace_is_400`.
- `test_list_envelope_and_order`: three initiatives → `results` ordered by `-created_at`, eight envelope keys.
- `test_guest_reads_but_cannot_write`: guest GET 200, POST/PATCH/DELETE 403.
- `test_progress_ignores_projects_caller_cannot_see`: initiative linked to an issue of `project` (completed) and one of `other_project` (started, private, caller not member) → caller sees `total == 1`, `completion == 1.0`; `project_ids == [str(project.id)]`.
- `test_external_id_lookup`: `?external_source=jira&external_id=ABC-1` returns that initiative (the reprise relies on it).
- `test_delete_is_soft`: 204, row has `deleted_at`.

- [ ] **Step 2: Run, expect 404s.**
- [ ] **Step 3: Implement.** Write permission: workspace role admin (20) or member (15); read: any active member.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat: serve initiatives through the v1 API`.

### Task 7: Initiative links to projects and work items

**Files:**
- Create: `apps/api/plane/majelan/api/initiative_links.py`
- Modify: `apps/api/plane/majelan/api/urls.py`
- Test: `apps/api/plane/tests/contract/api/majelan/test_initiative_links.py`

**Interfaces:**
- Consumes: `visible_projects`, `visible_issues` (Task 6).
- Produces: routes under `workspaces/<slug>/initiatives/<uuid:initiative_id>/`: `projects/` (body key `project_ids`), `work-items/` and `epics/` (same view and table, body keys `work_item_ids` and `epic_ids` respectively), each GET (envelope; work items default `per_page` 20), POST (bare array of every requested object), DELETE (JSON body, 204). Work items are serialized with `plane.api.serializers.IssueSerializer`, projects with `plane.api.serializers.ProjectSerializer`, so the SDK's `WorkItem` and `Project` models parse them.

- [ ] **Step 1: Write the failing tests**
- `test_add_work_items_returns_all_requested`: link `a`, then POST `[a, b]` → 200, two objects, one row per pair.
- `test_delete_unlinked_ids_is_204`: DELETE `{"work_item_ids": [c]}` never linked → 204; DELETE with no body → 204.
- `test_delete_then_post_like_mcp`: DELETE `[a]` then POST `[a]` → linked once, live row.
- `test_epics_route_shares_table`: POST `epics/` `{"epic_ids": [e]}` → visible in `work-items/` GET.
- `test_link_issue_from_other_workspace_is_400` and `test_link_issue_from_invisible_project_is_400`: nothing linked.
- `test_list_hides_invisible_project_items`: an item of `other_project` linked by an admin of that project is absent from the caller's GET and from `total_count`.
- `test_projects_link_and_unlink`: POST `{"project_ids": [p]}` → bare list of projects; GET envelope; DELETE → 204.

- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.** Body read with `request.data`; DRF parses a DELETE body when `Content-Type: application/json` is set. Re-linking after removal creates a new row (soft-deleted rows stay).
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat: link projects and work items to initiatives`.

### Task 8: Initiative labels

**Files:**
- Create: `apps/api/plane/majelan/api/initiative_labels.py`
- Modify: `apps/api/plane/majelan/api/urls.py` (catalogue routes placed before `initiatives/<uuid:initiative_id>/`)
- Test: `apps/api/plane/tests/contract/api/majelan/test_initiative_labels.py`

**Interfaces:**
- Produces: `workspaces/<slug>/initiatives/labels/` (GET envelope, POST), `.../initiatives/labels/<uuid:label_id>/` (GET, PATCH, DELETE), `.../initiatives/<uuid:initiative_id>/labels/` (GET envelope, POST `{"label_ids"}` → bare array, DELETE → 204, same rules as Task 7).

- [ ] **Step 1: Write the failing tests**: create/list/patch/delete a label; duplicate name → 400; `labels/` does not resolve as an initiative id; attach/detach on an initiative; `label_ids` appears on the initiative detail; a label of another workspace cannot be attached (400).
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.** Write: workspace admin or member.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat: add initiative labels`.

### Task 9: SDK contract tests

**Files:**
- Test: `apps/api/plane/tests/contract/sdk/__init__.py`, `apps/api/plane/tests/contract/sdk/test_epics_initiatives_sdk.py`

plane-sdk is pinned to 0.3.3 on purpose, not the latest release: the contract is defined against that version (spec). It is not added to `pyproject.toml` or `uv.lock` (`uv.lock` would conflict at every upstream tag merge): the tests run with `uv run --with plane-sdk==0.3.3 pytest ...` inside the test container, and the module skips itself with `pytest.importorskip("plane")` when the SDK is absent. If plane-sdk's dependencies conflict with the API's environment, report it before working around it.

- [ ] **Step 1: Write the tests**, marked `@pytest.mark.django_db(transaction=True)`, using the `plane_server` fixture and `PlaneClient(base_url=plane_server.url, api_key=api_token.token)`:
  - epics: `client.epics.create(...)`, `retrieve`, `update`, `list` (`.results`), `add_epic_issues(...)` / `list_epic_issues(...)`, `delete`;
  - initiatives: create with `CreateInitiative(name=..., state="ACTIVE")`, retrieve, update, list, `projects.add/list/remove`, `work_items.add/list/remove` (remove before add on the same id, as the MCP does), `labels.create/list` and attach/detach, delete;
  - features: `client.workspaces.get_features(slug).initiatives is True`; project features `epics` round trip;
  - work item types: `client.work_item_types.create(..., CreateWorkItemType(name="Epic"))` returns `is_epic=True`.
  Use the exact method names of plane-sdk 0.3.3 (`plane/api/epics.py`, `plane/api/initiatives/*`, `plane/api/work_item_types.py`); read them before writing, and fix the test, not the server, when a name differs from this list.
- [ ] **Step 2: Run**: `uv run --with plane-sdk==0.3.3 pytest plane/tests/contract/sdk -v` (in the `api-tests` container). Expected: all pass. A failure here is a contract bug in Tasks 1-8: fix it there, with a regression test in that task's test file.
- [ ] **Step 3: Run the whole suite**: `pytest plane/tests -q`. Expected: no failure that `main` does not already have (compare with a run on `origin/main` if any).
- [ ] **Step 4: Commit** `chore: run plane-sdk 0.3.3 against the epic and initiative endpoints`.

The SDK round trip for `epics.create` also asserts that `state`, `assignees` and `labels` come back as sent.

### Task 10: Documentation

**Files:**
- Modify: `docs/fork/README.md` ("What the fork adds": epics and initiatives; patches list complete), `docs/fork/plan.md` (Phase 2: app skeleton, types endpoints and features done; new line for epics and initiatives backend), `docs/fork/api-contract.md` (section pointing to the spec for epics and initiatives, and noting that workspace-level types and `import-work-item-types` are not served).

- [ ] **Step 1: Update the three files**; grep the repo for `features/`, `work-item-types`, `initiative` in `docs/` and fix anything they now contradict.
- [ ] **Step 2: Commit** `docs(fork): document epics and initiatives`.
