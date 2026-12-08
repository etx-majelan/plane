# majelanX fork of Plane Community Edition

This repository is an independent fork of [makeplane/plane](https://github.com/makeplane/plane), maintained by majelanX for its own self-hosted tracker. It is not affiliated with, endorsed by or supported by Plane Software, Inc. The code stays under the AGPL-3.0 license of the upstream project.

## What the fork adds

Plane Community Edition lacks features we need, and the fork adds them:

- work item types, built on the `IssueType` and `ProjectIssueType` models that upstream already ships;
- epics: a per-project `Epic` work item type (`is_epic`), turned on with the project `epics` feature or by creating a type named `Epic` (project admins only), with child work items and progress;
- initiatives: workspace-level groups of projects, work items and epics, with their own labels and progress;
- a GitHub integration through a GitHub App of our own (Plane's integration runs in `silo`, which only the paid edition ships). A work item key in a branch name, a pull request title or body, or a commit message links the branch, pull request or commit to the work item. Keys in a branch name or a pull request title also let pull request events and successful staging and production deployments move the work item through the project's state mapping. Settings: `MX_GITHUB_APP_ID` (the module is off while it is unset), `MX_GITHUB_APP_PRIVATE_KEY` (base64 of the PEM), `MX_GITHUB_WEBHOOK_SECRET`, `MX_GITHUB_ORG`, `MX_GITHUB_WORKSPACE_SLUG`, and the optional `MX_GITHUB_LINK_ONLY_REPOSITORIES`, `MX_GITHUB_PRODUCTION_ENV_REGEX` and `MX_GITHUB_STAGING_ENV_REGEX`. The backend is done; the web app's development panel and settings tab are not built yet;
- custom work item properties, with options and per-item values (planned, not built yet);
- worklogs (time tracking) (planned, not built yet).

The design of epics and initiatives is in [the spec](../superpowers/specs/2026-12-04-epics-initiatives-design.md), and the GitHub integration's in [its spec](../superpowers/specs/2026-12-07-github-integration-design.md).

The API follows the paths and payloads of the official [plane-python-sdk](https://github.com/makeplane/plane-python-sdk) v0.3.3 and [plane-mcp-server](https://github.com/makeplane/plane-mcp-server) v0.3.7, so both work against this server without changes. See [api-contract.md](api-contract.md).

The Jira import is not part of this repository.

## Branches and upstream

- `main` starts at upstream tag `v1.5.1`. Fork commits sit on top of it.
- We follow upstream release tags only, never upstream `preview`. Each new tag is merged into `main`; `main` is never force-pushed.
- Fork code lives in its own Django app with its own migrations. Upstream files get small patches only (app registration, URL includes, UI entry points), to keep upstream merges cheap.
- New files carry `SPDX-License-Identifier: AGPL-3.0-only` and a majelanX copyright line. Upstream headers are left as they are.

Patches to upstream files, to check at each tag merge:

- `packages/constants/src/endpoints.ts`: `GOD_MODE_URL` ends with `/`. The admin app's router basename is `/god-mode/`, and on `/god-mode` it renders nothing, so the "Get started" button of a new instance left every browser on the loading spinner. Upstream hides it with a redirect in `apps/proxy`, which a Kubernetes ingress does not have.
- `apps/web/caddy/Caddyfile` and `apps/admin/caddy/Caddyfile`: no `rate_limit`. The 300 requests per minute per client IP were exhausted by a single page load (several hundred JS chunks), and every user behind one NAT or VPN address shares that budget. The 429 responses have no body or content type, and Safari then downloads a file instead of showing the page (makeplane/plane#10341, #10340). Rate limiting belongs at the edge.
- `apps/api/plane/authentication/adapter/oauth.py`: after an SSO (OAuth) login, `plane.majelan.sso.reactivate_suspended_memberships` reactivates the user's suspended workspace memberships and their project memberships in those workspaces. Upstream only reattaches the account to its email and leaves it suspended until someone invites it again; we pre-create every person suspended and want their first login to bring them in. Side effect: a member removed from a workspace comes back at their next SSO login (deactivate the account instead to keep them out).
- `apps/api/plane/settings/common.py`: `INSTALLED_APPS` lists `plane.majelan`, the fork's own Django app (epics, initiatives, feature flags), after `plane.authentication`, and its `ready()` connects the membership signals.
- `apps/api/plane/settings/common.py`: when `AMQP_URL` starts with `sqs://`, `CELERY_BROKER_TRANSPORT_OPTIONS` sets the region (`AWS_REGION`) and one predefined queue, `celery`, at the URL in `SQS_QUEUE_URL`. Our deployment uses Amazon SQS as the Celery broker instead of RabbitMQ, and upstream has no setting for transport options. kombu then takes its AWS credentials from the pod's IRSA role and never lists or creates queues. SQS has no fanout, so Celery turns off remote control: `celery inspect` and `celery control` get no answer.
- `apps/api/plane/celery.py`: the ten upstream daily beat entries run from 12:00 to 15:45 UTC instead of 00:00 to 03:45 UTC, and the fork adds two entries for the GitHub integration: `check-every-day-to-purge-github-deliveries` at 16:00 UTC deletes webhook deliveries older than 30 days, and `majelan-github-replay-failed-deliveries`, an interval entry run every 15 minutes, asks GitHub to redeliver what the webhook could not store while the database was stopped and re-runs stored deliveries that were never processed, at most twice each (beat loads interval entries at any hour). costs-manage-dev-resources stops the shared-services RDS on weekday nights (20:00 to 06:30 Paris time) and all weekend. Beat (django-celery-beat 2.9) exits when the database goes away, and on restart it only loads the crontab entries due within two hours of the current hour, so the night entries would never run. A daily entry added upstream needs the same shift: `apps/api/plane/tests/unit/bg_tasks/test_beat_schedule.py` fails until it gets one.
- `apps/api/plane/db/management/commands/wait_for_db.py`: calls `ensure_connection()`, so a pod restarted while the database is stopped waits there. Upstream only took the lazy connection handler, which never fails, and the pod then crashed in `wait_for_migrations` and stayed in CrashLoopBackOff until morning.
- `apps/api/plane/api/urls/__init__.py`: appends `plane.majelan.api.urls` to the v1 API routes (`/api/v1/workspaces/<slug>/features/`, `/api/v1/workspaces/<slug>/projects/<id>/features/`, `/api/v1/workspaces/<slug>/projects/<id>/work-item-types/`, `/api/v1/workspaces/<slug>/projects/<id>/epics/` with `<epic_id>/` and `<epic_id>/issues/`, and `/api/v1/workspaces/<slug>/initiatives/` with `labels/`, `labels/<label_id>/`, `<initiative_id>/`, and the `projects/`, `work-items/`, `epics/` and `labels/` links of an initiative).
- `apps/api/plane/api/urls/__init__.py`: includes `plane.majelan.subscribers`, a read-only v1 route `work-items/<id>/subscribers/` listing a work item's subscriber emails.
- `apps/api/plane/app/views/project/member.py`, `app/views/project/invite.py`, `app/views/workspace/invite.py` and `plane/majelan/sso.py`: one `notify_membership(...)` call after a `bulk_create` or `.update()` on memberships. Plane sends no webhook when membership changes; `plane.majelan.members` sends a `project_member` event (`data`: `project_id`, `project_identifier`, both null for a workspace-level change) to the workspace's webhooks subscribed to project events. Kiln uses it to show each person the tickets of their projects. Saves and deletes go through signals; these calls cover the writes that skip them. A new bulk membership write upstream needs the same call.
- `apps/api/plane/app/urls/__init__.py`: appends `plane.majelan.app.urls`, the web app's cookie-session twins of the v1 routes above, at `/api/workspaces/<slug>/`: `features/`, `projects/<id>/features/`, `projects/<id>/epics-progress/` (the v1 epic list, GET only) and `initiatives/` with the same sub-routes as v1. It also serves the epic routes the web calls (`projects/<id>/epics/`, `epics-detail/`, `v2/epics/`, `epics/list/`, `epics/<id>/` and its history, comments, reactions, relations, `issues/`, `links/`, `subscribe/`, `archive/`, `description-versions/`, plus `/api/assets/v2/.../epics/<id>/attachments/`) with the upstream app views, narrowed to epics where they list or open work items, and `projects/<id>/issues/<id>/type/` (PATCH `{"is_epic": bool}`), the only route that turns a work item into an epic and back. It also serves the GitHub integration's routes: `/api/majelan/github/webhook/` (GitHub's deliveries, no session), `projects/<id>/issues/<id>/development/` with `branches/` (the work item's development panel and branch creation), `github/repositories/` and `projects/<id>/github/` (the project's repositories and state mapping).
- `apps/api/plane/app/views/issue/base.py`, `app/views/cycle/issue.py`, `app/views/module/issue.py`, `app/views/view/base.py`: the web's work item lists leave epics out. `IssueViewSet` (`issues/`, in `list` only, so PATCH still reaches epics), `IssueDetailEndpoint` (`issues-detail/`), `IssueListEndpoint` (`issues/list/`), `IssuePaginatedViewSet` (`v2/issues/`), `CycleIssueViewSet`, `ModuleIssueViewSet` and `WorkspaceViewIssuesViewSet` (lists only) carry `EXCLUDE_EPICS = True` and filter with `plane.majelan.epic_type.NOT_EPIC` when it is true; the fork's epic subclasses set it to `False`. `IssuePaginatedViewSet.list` also counts `self.get_queryset()` instead of every work item of the project, so `total_results` and the cursor match the rows. `search-issues/` is not patched: pickers still offer epics. In `base.py`, `IssueViewSet.retrieve` (`issues/<id>/`) and `IssueDetailIdentifierEndpoint` (`work-items/<KEY-N>/`) also annotate `is_epic` with `plane.majelan.epic_type.IS_EPIC`, so a work item page loaded fresh knows whether it shows an epic; the list payloads are not annotated. `IssueViewSet.destroy` (`issues/<id>/`, which the work item page uses for an epic too) un-parents an epic's children before the delete, as the v1 and app epic routes do, so the related-objects soft delete does not take them. `BulkDeleteIssuesEndpoint` (`bulk-delete-issues/`) un-parents the children of the epics it deletes, which would otherwise keep a deleted parent.
- `apps/api/plane/app/views/issue/sub_issue.py`: `SubIssuesEndpoint.post` (`issues/<id>/sub-issues/`) answers 400 and changes nothing when the parent is an epic and a listed sub-issue is an epic (`plane.majelan.epic_type.refuses_epic_children`).
- `apps/api/plane/app/serializers/issue.py`: `IssueCreateSerializer.validate` calls `plane.majelan.epic_type.check_issue_update`. On an update it refuses a `type` or `type_id` change (400; `issues/<id>/type/` switches it) and an epic parent for an epic, the rule of the v1 epic endpoints. `IssueDetailSerializer` adds `type_id` and `is_epic` (read-only; `is_epic` is filled only where the view annotates it, see `app/views/issue/base.py`).
- `apps/api/plane/bgtasks/issue_activities_task.py`: `ISSUE_ACTIVITY_MAPPER` maps `type_id` to `plane.majelan.epic_type.track_type`, which writes a `type` history row when the caller's `current_instance` carries the old `type_id` (the type switch, the v1 serializers and, since `IssueDetailSerializer` carries `type_id`, the app's work item and intake updates). An app update that sends a different `type_id` is refused before it is logged, so it never records a false change.
- `apps/api/plane/api/views/issue.py`: the v1 work item list (`IssueListCreateAPIEndpoint.get`) accepts the PQL subset the Plane MCP sends to list epics and epic children, parsed by `plane.majelan.pql`: `type = "<uuid>"` and `childOf("KEY-N")`, joined by `AND`. Any other `pql`, or `pql` sent with `filters`, keeps the upstream 400. `IssueDetailAPIEndpoint.delete` (`work-items/<id>/`, which the fork's v1 `epics/<id>/` DELETE inherits) un-parents an epic's children after the permission check and before the delete, so the related-objects soft delete does not take them.
- `apps/api/migrations_lockfile.txt`: a `majelan:` line naming the latest migration of `plane.majelan` (initiatives and their links and labels). `makemigrations` writes it; keep it when merging an upstream tag that changes the `db:` line.
- `packages/types/src/index.ts`: re-exports `./majelan/initiative` (the initiative, initiative label and progress types of the fork) and `./majelan/github` (the GitHub integration's development panel, repository and project settings types).
- `apps/web/store/root.store.ts`: adds the fork's `initiative` store (`store/majelan/initiative.store.ts`), created in the constructor and again in `resetOnSignOut`.
- `apps/web/app/routes/core.ts`, `apps/web/components/navigation/use-navigation-items.ts`, `apps/web/components/workspace/sidebar/project-navigation.tsx`, `apps/web/components/project/settings/features-list.tsx`, `apps/web/components/issues/issue-layouts/empty-states/project-epic.tsx`, `packages/i18n/src/locales/{en,fr}/common.json`: the project Epics tab. A route `:workspaceSlug/projects/:projectId/epics` (the fork's `epics/(list)` page), an Epics item after Work items in both project navigation lists, shown when `useProjectEpics` reports epics on, the fork's admin-only Epics switch (`ProjectEpicsToggle`, with the `epics_description` string) in the features step of the new-project modal, and the epics empty state, empty upstream, with a "New epic" call to action for admins and members.
- `packages/types/src/settings.ts`, `packages/constants/src/settings/project.ts`, `apps/web/components/settings/project/sidebar/item-icon.tsx`, `apps/web/app/routes/core.ts`: a `features_epics` tab in Project settings > Features (admins only, `EpicOutline`) and its route `:workspaceSlug/settings/projects/:projectId/features/epics`, the fork's page with the same `ProjectEpicsToggle`. Without it an existing project, such as one from the Jira import, had no web way to turn epics on.
- `apps/web/components/epic-modal/modal.tsx`: `CreateUpdateEpicModal`, empty upstream, renders the work item modal with `isEpic`, without the draft wrapper (a draft would be a work item), and refreshes the Epics tab list after a create.
- `apps/web/components/issues/issue-modal/modal.tsx`: an optional `isEpic` prop on `IssuesModalProps`.
- `apps/web/components/issues/issue-modal/base.tsx`: with `isEpic`, creates through `POST projects/<id>/epics/` and updates through `PATCH projects/<id>/epics/<id>/` (`IssueService(EIssueServiceType.EPICS)`) instead of the work item store. A file-level `oxlint-disable no-shadow` silences upstream's warnings, which the pre-commit hook denies.
- `packages/i18n/src/locales/{en,fr}/work-item.json`: the `epic.edit` and `epic.switch_type_failed` strings, and the `development.*` strings of the GitHub development panel.
- `apps/web/components/issues/issue-detail/issue-activity/activity/activity-list.tsx`: a `type` case rendering the fork's `IssueTypeActivity` ("changed the type to Epic / Work item"). Upstream renders nothing for that field, so a type switch left an empty row in the activity.
- `apps/web/store/issue/issue-details/issue.store.ts`: `fetchIssueWithIdentifier` always loads an item's activity, comments, sub-work items, relations, links and subscription into `issueDetail`. Upstream sends an epic's into `epicDetail`, which only the paid epic page reads; CE opens epics in the work item page, so on a fresh load an epic showed no sub-work items and an endless activity loader. A file-level `oxlint-disable promise/always-return` keeps upstream's two warnings from blocking the pre-commit lint.
- `apps/web/components/issues/issue-type-switcher.tsx`: when epics are on for the project, a "Work item / Epic" menu after the identifier, read-only for guests and archived or locked items. It calls `projects/<id>/issues/<id>/type/`, shows the API's 400 message in a toast, then writes the item's `is_epic` and `type_id` to the store and refreshes the Epics tab list and the activity. The current type is the payload's `is_epic`.
- `packages/constants/src/workspace.ts`, `apps/web/components/workspace/sidebar/helper.tsx`, `apps/web/components/workspace/sidebar/sidebar-item.tsx`: an Initiatives item after Projects in the sidebar's Workspace section, for admins, members and guests, linking to `/<slug>/initiatives/`. `sidebar-item.tsx` lists `initiatives` among its always-shown keys, as upstream does for `projects`; without it the item only shows once pinned.
- `apps/web/app/routes/core.ts`: the routes `:workspaceSlug/initiatives` and `:workspaceSlug/initiatives/:initiativeId`, the fork's initiatives list and initiative page (`(projects)/initiatives`).
- `apps/web/components/workspace/billing/comparison/plans.tsx`: no Epics or Initiatives rows in the plan comparison; the fork ships both in CE.
- `packages/i18n/src/locales/{en,fr}/navigation.json` and `workspace.json`: the `sidebar.initiatives` label and the `initiative.*` strings of the initiatives list, modal, initiative page and work item sidebar.
- `apps/web/components/issues/issue-detail/sidebar-sections.tsx`: an Initiatives row after Estimate in the Details group (full page and peek view), the fork's `WorkItemInitiatives`. It lists the initiatives linked to the work item as links to their pages; admins and members can add the item to an initiative or remove it, guests and archived items get the list only.
- `apps/web/components/issues/issue-detail-widgets/issue-detail-widget-collapsibles.tsx`: the fork's `WorkItemDevelopmentPanel` (`components/majelan/github/`) after the attachments, in the full page and the peek view, not behind `hideWidgets`. It reads `projects/<id>/issues/<id>/development/` and renders nothing while loading, on any error (guests get 403) or when the GitHub module is off; otherwise a Development section with the pull requests, branches, commits and environments reached, and a Create branch button for admins and members. Its open state lives in the component, not in the store's open widgets.

Set up a clone:

```bash
git clone git@github.com:etx-majelan/plane.git
cd plane
git remote add upstream https://github.com/makeplane/plane.git
git remote set-url --push upstream DISABLE
```

Take a new upstream tag:

```bash
git fetch upstream tag vX.Y.Z --no-tags
git fetch origin
git switch -c sync/vX.Y.Z origin/main
git merge --no-ff vX.Y.Z -m "chore: merge upstream vX.Y.Z"
git push -u origin sync/vX.Y.Z
```

Resolve conflicts in the merge commit, run the tests, and check that the fork's migrations still depend on an existing upstream migration. Then open a pull request and merge it with **Create a merge commit**. A squash or rebase merge drops the upstream tag from `main`'s history, and the next sync would hit every conflict again.

## Releases and images

A tag `vX.Y.Z-mx.N` on `main` (`X.Y.Z` = the upstream tag `main` is based on, `N` = the fork release) runs `.github/workflows/fork-images.yml`, which pushes to ECR in shared-services (`822365211807.dkr.ecr.eu-west-3.amazonaws.com`):

- `plane/backend` and `plane/web`, built from the fork (arm64, GitHub-hosted runners: the organisation's self-hosted runners do not take public repositories);
- `plane/admin`, `plane/space` and `plane/live`, the upstream `vX.Y.Z` images copied under the fork tag, because the plane-ce chart uses one `planeVersion` for every component.

The CI credentials come from security-iam-management (`configs/projects/plane`), the repositories from plane-infrastructure (`ecr.tf`). Deploying a release means setting `planeVersion` to the new tag in plane-infrastructure and syncing `plane-app` (see its README).

Upstream workflows stay in `.github/workflows` (deleting them would conflict at every upstream merge) but are disabled in the repository settings; only `fork-images.yml` is enabled.

## Documents

- [plan.md](plan.md): scope, decisions and phases.
- [findings.md](findings.md): facts checked while planning (upstream layout, trademark status, the Hangar fork).
- [api-contract.md](api-contract.md): the endpoints and payloads the official SDK and MCP server expect.
