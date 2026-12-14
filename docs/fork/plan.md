# Plan: majelanX fork of Plane CE

> Working notes for agents (scope, decisions, phase log). People start at [README.md](README.md).

Status 2026-12-03: repo etx-majelan/plane created (standalone, public, Actions disabled), `main` = upstream v1.5.1 + fork docs. Next: Phase 2 (backend).

Status 2026-12-04: epics and initiatives backend done on branch `feat/epics-initiatives-backend` (not merged). Its migration `majelan.0001_initial` is not applied anywhere yet.

Status 2026-12-05: epics and initiatives web UI done on branch `feat/epics-initiatives-web`, stacked on the backend branch (neither merged). Clicked through locally against the test compose API with `pnpm dev`.

## Goal

Replace Jira with Plane Community Edition, forked publicly (AGPL-3.0-only) in the etx-majelan org, adding what CE lacks for us:

1. Work item types (CE already ships the `IssueType` / `ProjectIssueType` models, UI stubbed).
2. Custom work item properties (types text, number, date, boolean, option, multi-option, member).
3. Worklogs (time tracking).
4. Epics and initiatives (spec: docs/superpowers/specs/2026-12-04-epics-initiatives-design.md).
5. GitHub integration, a GitHub App inside the fork (spec: docs/superpowers/specs/2026-12-07-github-integration-design.md). Plane's own integration needs `silo`, which CE does not ship.

Out of the fork, built separately:

- Integration with our internal tooling.
- Jira import: not planned here.

## Principles (decided)

- New code in a separate Django app (`plane.majelan` or similar) with its own migrations depending on the last upstream `db` migration of the base tag (`db.0125_reset_project_deploy_board_identity` at v1.5.1). Never add migrations to `plane/db/migrations`: Hangar's 0122-0136 collide with upstream 0122-0125.
- Reuse `db.IssueType` / `ProjectIssueType` untouched for types; properties and worklogs are new models with FKs to upstream models.
- API under `/api/v1/...` with API-key auth (the v1 `BaseAPIView`), paths and schemas taken from plane-python-sdk v0.3.3 / plane-mcp-server v0.3.7, so the official SDK and MCP work unchanged. Session-auth app endpoints for the web UI are separate.
- Follow upstream release tags (v1.5.1, then each stable tag), never `preview`. Each tag is merged into `main` through a pull request merged with a merge commit (decided 2026-12-03): no force-push, and `main` keeps the upstream tag as an ancestor.
- Frontend: v1.5.1 no longer has the `apps/web/ce/` extension stubs (0 files) that Hangar plugs into; extension now means patching upstream components (`components/issues/issue-type-switcher.tsx`, `hooks/use-issue-properties.tsx`, inbox and draft property panels). Keep each patch small and put new UI in new files.
- New files carry `SPDX-License-Identifier: AGPL-3.0-only` and a majelanX copyright line; upstream headers untouched (upstream `copyright-check` runs addlicense on .py/.ts/.tsx).
- README states: independent fork, not affiliated with or endorsed by Plane Software, Inc.

## Hangar (szymczag/hangar) reuse verdict

Write our own; read Hangar for ideas and tests. Details in findings.md.

## Phases

### Phase 0: repo bootstrap

- [x] Name `plane`, standalone repo (user, 2026-12-03).
- [x] Repo created public, Actions disabled at repo level before the first push (no upstream workflow can run).
- [x] `main` branched from upstream tag v1.5.1, `upstream` remote with push disabled.
- [x] README notice (non-affiliation) + docs/fork/.
- [x] When our own CI lands (Phase 4): re-enable Actions with an allow-list, `gh workflow disable` the upstream workflows (keep the files, deleting them creates conflicts at each upstream merge).
- [x] Repo settings: require approval for fork-PR workflows. The org runner groups refuse public repositories (checked 2026-12-04), so the fork CI uses GitHub-hosted `ubuntu-24.04-arm` runners, with the AWS credentials in the `ci_etx-majelan-shared-services` environment, on tag pushes only.

### Phase 1: API contract

- [x] Contract extracted from plane-python-sdk v0.3.3 and plane-mcp-server v0.3.7: docs/fork/api-contract.md.
- [x] MVP = v1 only (MCP calls no v2 endpoint for these features): types (project + workspace, import into project, type/property links), properties (per type, flat per project, workspace), options, values (GET/POST/DELETE), worklogs CRUD + `total-worklogs`, workspace and project `features` (GET/PATCH, MCP reads `work_item_types`), `type_id` on work items. v1 lists are bare JSON arrays.
- [x] Worklog `duration` is an integer number of minutes (developers.plane.so, Create a worklog: "Time spent, in minutes"; the MCP agrees, the SDK docstring saying seconds is wrong).
- [x] MCP plan-gating, rule for our endpoints: a 402, or a 400 containing "upgrade your plan to enable X", means "not available"; our endpoints must never answer that way.

### Phase 2: backend (separate Django app)

- [x] App skeleton, registered in INSTALLED_APPS (one-line upstream patch), URLs included from `plane/api/urls` (one-line patch).
- [x] Feature flags: v1 workspace features (fixed: `initiatives` true, false since INFRA-116 on 2026-12-14, `work_item_types` false, PATCH refuses changes) and project features (PATCH admin-only; `epics` on seeds the `Epic` type and turns types on).
- [x] Work item types: v1 endpoints over upstream `IssueType`/`ProjectIssueType`, project level only; project flag `is_issue_type_enabled` already exists. Workspace-level types and `import-work-item-types` are not served.
- [x] Epics and initiatives backend: epic endpoints with children and progress, the PQL subset the MCP sends (`type = "<uuid>"`, `childOf("KEY-N")`, `AND`), initiative models, CRUD, links to projects, work items and epics, initiative labels. plane-sdk 0.3.3 contract tests: `uv run --with plane-sdk==0.3.3 pytest plane/tests/contract/sdk`.
- [x] GitHub integration backend: webhook and delivery replay, links of branches, pull requests and commits, state automation, bot comment, deployments, session routes for the web.
- [ ] Properties: models (property, option, value), validators, v1 endpoints.
- [ ] Worklogs: model + v1 endpoints; project flag `is_time_tracking_enabled` already exists.
- [ ] Activity entries for property and worklog changes (the work item history must show them).
- [ ] Contract tests for what remains (types, properties, worklogs): run plane-python-sdk v0.3.3 against a test server for each of their endpoints; plus unit tests for validators.

### Phase 3: web UI

- [x] Epics: Epics switch in Project settings > Features and the new-project modal, project Epics tab with progress, epic create/edit modal, epic page (the work item page in epic mode, children and progress), Work item / Epic switch with history rows, epics left out of the work item lists, children kept when an epic is deleted.
- [x] Initiatives: workspace sidebar entry, list filtered by state and label, create/edit modal with labels, initiative page (description, properties, work item and project tabs, progress), Initiatives row in the work item sidebar; the plan comparison drops the Epics and Initiatives upsell rows. INFRA-116 (2026-12-14) removed the sidebar entry and the work item row; the list and page stay reachable by URL.
- [x] GitHub integration: development panel, create-branch dialog, project settings tab. Live since v1.5.1-mx.4 (2026-12-08).
- [ ] Type picker in issue create/edit (replace the stubbed switcher).
- [ ] Property panel in the work item sidebar, create modal, inbox, draft.
- [ ] Worklog: log time modal, list in the work item, total per work item.
- [ ] Project settings pages: enable types / time tracking, manage types and properties.
- [ ] Remove/adjust the CE "upgrade" upsells for these three features.

### Phase 4: images and CI

- [x] Build `plane/backend`, `plane/web` and `plane/live` (the live server must know the fork's editor marks); admin and space are the upstream images copied to ECR under the fork tag (the chart renders `<image>:<planeVersion>` for every component).
- [x] arm64 images (our cluster runs arm64 nodes), built on native arm64 runners.
- [x] Tag scheme: `v1.5.1-mx.N` (`.github/workflows/fork-images.yml`, see README "Releases and images").
- [ ] CI: backend tests + contract tests + web build on PRs.

### Phase 5: deploy (plane-ce Helm chart)

- [x] Point the chart's `web.image`, `api.image`, `worker.image` and `beatworker.image` at the fork images; any extra web Deployment must use the fork web image too.
- [ ] Smoke test: MCP server (PLANE_BASE_URL) creates a type, a property, a value, a worklog.

### Phase 6: upstream sync routine

- [x] Manual procedure in docs/fork/README.md (merge the tag in a `sync/<tag>` branch, PR, merge commit).
- [ ] Workflow: on a new upstream stable tag, open that PR automatically.
- [ ] Check after each sync that our app migrations still depend on an existing upstream migration and that no upstream migration conflicts.

### Later (outside the fork)

- [ ] Internal tooling integration.
- [ ] Data migration from Jira (if wanted).

## Do not

- Push to `upstream` (set its push URL to DISABLE in every clone).
