# Findings: majelanX fork of Plane CE

> Working notes for agents (facts checked while planning). People start at [README.md](README.md).

## Upstream facts (checked 2026-12-03)
- Latest stable: v1.5.1 (2026-11-25); v1.5.0 2026-11-16; v1.4.3 2026-10-28. Chart plane-ce 1.9.2 (`planeVersion: v1.5.1`).
- Django apps at v1.5.1: analytics, app, space, bgtasks, db, utils, web, middleware, license, api, authentication. Last `db` migration: `0125_reset_project_deploy_board_identity`.
- `apps/web/ce/` does not exist at v1.5.1 (ce/ee split removed 2026-07, PR #9245). Extension points are now upstream files: `apps/web/components/issues/issue-type-switcher.tsx`, `apps/web/hooks/use-issue-properties.tsx`, `use-project-issue-properties.ts`, inbox and draft `issue-properties.tsx`.
- Dockerfiles: `apps/api/Dockerfile.api`, `apps/web/Dockerfile.web`, `apps/admin/Dockerfile.admin`, `apps/space/Dockerfile.space`, `apps/live/Dockerfile.live`.
- Upstream workflows: build-branch, check-version, codeql, copyright-check (addlicense -check on .py/.ts/.tsx, migrations ignored), feature-deployment, i18n-sync-check, migration-check, pull-request-build-lint-api, pull-request-build-lint-web-apps, react-doctor.
- Chart plane-ce 1.9.2 images: `artifacts.plane.so/makeplane/plane-{frontend,space,admin,live,backend}` per component, tag from global `planeVersion`.

## Trademark (checked 2026-12-03)
- USPTO serial 99169453 "PLANE" (Plane Software, Inc., classes 9 and 42, filed 2025-05-05): abandoned 2026-04-14 for failure to respond. Not registered.
- WIPO Global Brand Database, "PLANE" in classes 9+42, offices US/EM/GB/IN/WO: no live mark owned by Plane Software.
- The plane repo v1.5.1 has no trademark policy file; LICENSE is plain AGPL-3.0. Hangar's README claims "Plane" and the logo are Plane Software's trademarks: unregistered rights may still exist (name in use since ~2022, logo). Not legal advice.
- Practical reading: naming the repo `plane` (standard GitHub fork naming) with a non-affiliation notice is common; distributing renamed builds avoids any doubt.

## Hangar (szymczag/hangar) analysis (2026-12-03)
- Base v1.4.0 (merge-base 917b23a6c, 2026-07-31), 1758 commits ahead, 1741 by one author.
- vs base: 1182 upstream files modified, 1645 renamed (packages/propel -> packages/makeplane-propel), 877 deleted, 3763 added.
- `git merge-tree` with v1.5.1: 756 conflicts (web 255, i18n 158, api 122, editor 40).
- Types: patches core `plane/db/models/issue_type.py` (+46) and core migration `0127_issue_type_system_keys`; routes `/api/workspaces/<slug>/projects/<id>/issue-types/` (session auth).
- Properties: separate app `plane/ext` (`ext/models/issue_property.py`, `ext/utils/property_validators.py`), migration `ext/0002`, routes `.../issue-types/<id>/properties/`, `.../issues/<id>/property-values/`. Includes Hangar-specific `SystemKey` (workshop_*).
- Worklogs: `ext/models/worklog.py` (`IssueWorkLog`, minutes, max 1440, CHECK constraint, table `ext_issue_worklogs`), `ext/views/worklog.py`, migration `ext/0003`; routes `.../issues/<id>/worklogs/`. UI under `apps/web/ce/components/issues/worklog/*`.
- No `/api/v1` routes for any of the three: incompatible with plane-python-sdk / plane-mcp-server (which call `.../work-item-types`, `.../work-item-properties`, `.../work-items/<id>/worklogs`).
- Tests: contract tests `apps/api/plane/tests/contract/app/test_issue_property_app.py` (32), `test_inline_property_values_app.py` (31), `test_worklog_app.py` (19), `test_worklog_activity_surfaces.py` (12); web `worklog.test.ts`, `issue-types.test.tsx`.
- New files: `Copyright (c) 2026-present Maciej Szymczak and contributors`, `SPDX-License-Identifier: AGPL-3.0-only`. Reuse of code requires keeping those headers.
- Verdict: write our own; reuse ideas from worklog model/UI, property validators and the contract tests.

## SDK / MCP
- plane-python-sdk latest v0.3.3 (2026-11-24), plane-mcp-server latest v0.3.7 (2026-11-24).
- SDK modules: `plane/api/work_item_types.py`, `plane/api/work_item_properties/{base,options,values}.py`, workspace-level types/properties, `work_item_type_governance`, and a v2 API (`plane/api/v2/work_item_types`, `work_item_properties`, `worklogs.py`, `work_items/worklogs.py`).
- Detailed contract: [api-contract.md](api-contract.md).
