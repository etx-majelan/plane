# majelanX fork of Plane Community Edition

An independent fork of [makeplane/plane](https://github.com/makeplane/plane) that adds what our self-hosted tracker needs and Plane's free edition lacks. It is not affiliated with Plane Software, Inc., and keeps the AGPL-3.0 license. How the majelanX team uses Plane is in the [plane-infrastructure wiki](https://github.com/etx-majelan/plane-infrastructure/wiki) (organization only).

| The fork adds                                                                                                                                                                                                                                                                                                                                                                                                                         | Documented in                                                       |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| Work item types, epics, initiatives (hidden)                                                                                                                                                                                                                                                                                                                                                                                          | [spec](../superpowers/specs/2026-12-04-epics-initiatives-design.md) |
| GitHub integration through our own GitHub App; the state of a work item a pull request drives is locked for non-admins                                                                                                                                                                                                                                                                                                                | [github-integration.md](github-integration.md)                      |
| Slack integration: create and link work items, two-way thread sync, project notifications, DMs and link previews                                                                                                                                                                                                                                                                                                                      | [slack.md](slack.md)                                                |
| Page status, with reviewers, that moves the work item named in the title                                                                                                                                                                                                                                                                                                                                                              | [page-status.md](page-status.md)                                    |
| Work items proposed by an AI agent from an Approved page, created once the user picks them                                                                                                                                                                                                                                                                                                                                            | [page-work-items.md](page-work-items.md)                            |
| Module and epic filters on the Pages list; a module picked when creating a page                                                                                                                                                                                                                                                                                                                                                       | [page-status.md](page-status.md)                                    |
| Page categories, shown as a tree under Pages in the sidebar, and labels as page tags                                                                                                                                                                                                                                                                                                                                                  | [page-status.md](page-status.md#categories-and-tags)                |
| Monthly cycles on the calendar year: a work phase, then a buffer of 5 working days, created ahead by a daily task                                                                                                                                                                                                                                                                                                                     | [cycles.md](cycles.md)                                              |
| A target month on epics, next to their start and due dates, with the quarter and the monthly cycle it falls in; the epic list grouped by quarter                                                                                                                                                                                                                                                                                      | [cycles.md](cycles.md#target-month-on-epics)                        |
| Inline comment threads on pages                                                                                                                                                                                                                                                                                                                                                                                                       | [page-comments.md](page-comments.md)                                |
| Pages in the public API: list, read, create, change, archive and delete, also while someone has the page open                                                                                                                                                                                                                                                                                                                         | [pages-api.md](pages-api.md)                                        |
| Workspace labels shared by every project; a work item needs at least one label                                                                                                                                                                                                                                                                                                                                                        | [labels.md](labels.md)                                              |
| States, GitHub and page-status mappings, auto-archive, auto-close and the estimate set once for the workspace for every project                                                                                                                                                                                                                                                                                                       | [workspace-states.md](workspace-states.md)                          |
| A default work item template, with a bug variant, filled in at creation in the web app and through the API                                                                                                                                                                                                                                                                                                                            | [work-item-template.md](work-item-template.md)                      |
| Workflow rules per project: a state change or an added label sets a state, assigns or adds a label                                                                                                                                                                                                                                                                                                                                    | [workflow-rules.md](workflow-rules.md)                              |
| Fork settings and toggles stored as JSON per workspace, project or work item, so a new one needs no migration                                                                                                                                                                                                                                                                                                                         | [Fork settings](#fork-settings)                                     |
| Mermaid diagrams in the editor, Time estimates (Enterprise-only upstream), module completion percentage on the timeline, archiving a module at 100%, a workspace roadmap of modules, moving a work item to another project with its old key kept, a workspace word to show instead of "project", and smaller fixes: SSO joins pre-created members, membership webhooks, Celery on SQS, the nightly database stop, no Caddy rate limit | [upstream-patches.md](upstream-patches.md)                          |

Custom work item properties and worklogs are planned, not built. The API matches the official [plane-python-sdk](https://github.com/makeplane/plane-python-sdk) v0.3.3 and [plane-mcp-server](https://github.com/makeplane/plane-mcp-server) v0.3.7 ([api-contract.md](api-contract.md)). The Jira import is not in this repository.

## Branches and upstream

- `main` starts at upstream tag `v1.5.1`. Fork commits sit on top of it.
- We follow upstream release tags only, never upstream `preview`. Each new tag is merged into `main`; `main` is never force-pushed.
- Fork code lives in its own Django app with its own migrations. Upstream files get small patches only (app registration, URL includes, UI entry points), to keep upstream merges cheap.
- New files carry `SPDX-License-Identifier: AGPL-3.0-only` and a majelanX copyright line. Upstream headers are left as they are.

Every patch to an upstream file is listed, with its reason, in [upstream-patches.md](upstream-patches.md): check them at each tag merge, and add a line there in the commit that adds a patch.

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

## Working on the fork

Fork code lives in its own places, so upstream merges rarely touch it:

| Part                                                                                    | Where                                                                                                                                             |
| --------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| Django app `plane.majelan` (models, migrations, API and app routes, GitHub integration) | `apps/api/plane/majelan/`                                                                                                                         |
| API tests                                                                               | `majelan` folders under `apps/api/plane/tests/unit/`, `tests/contract/api/` and `tests/contract/app/`, and `tests/contract/api/test_majelan_*.py` |
| Web components and pages                                                                | `apps/web/components/majelan/`, the fork's routes in `apps/web/app/routes/core.ts`                                                                |
| Web store                                                                               | `apps/web/store/majelan/`                                                                                                                         |
| Shared types                                                                            | `packages/types/src/majelan/`                                                                                                                     |
| Strings                                                                                 | `packages/i18n/src/locales/en/` and `fr/`, every fork string in both                                                                              |
| Fork documentation                                                                      | `docs/fork/` and the specs in `docs/superpowers/specs/`                                                                                           |

A change goes on a branch from `origin/main` and through a pull request. Before opening it:

- run the API tests in containers (`./setup.sh` creates `apps/api/.env` first): `docker compose -f docker-compose-test.yml run --rm --build api-tests pytest plane/tests/unit/majelan plane/tests/contract/api/majelan plane/tests/contract/api/test_majelan_work_item_subscribers.py plane/tests/contract/app/majelan`, or plain `pytest` for the whole suite;
- for web changes, run `pnpm turbo run check:types --filter=web` and, in `apps/web`, `pnpm check:lint` (upstream code already carries warnings: add none). The pre-commit hook formats staged files with oxfmt and fails on any oxlint warning in them;
- for API changes, `python manage.py makemigrations --check --dry-run` in `apps/api` must report no changes: `.github/workflows/fork-migration-check.yml` runs it on every pull request to `main` and fails on a model change without its migration or a stale `migrations_lockfile.txt`;
- when the change patches an upstream file, add or update its line in [upstream-patches.md](upstream-patches.md), and update this folder's documents in the same commit when the change makes them wrong.

A merged change reaches production through a release (below), then a deployment in the infrastructure repository.

## Releases and images

A tag `vX.Y.Z-mx.N` on `main` (`X.Y.Z` = the upstream tag `main` is based on, `N` = the fork release) runs `.github/workflows/fork-images.yml`, which pushes to ECR in shared-services (`822365211807.dkr.ecr.eu-west-3.amazonaws.com`):

- `plane/backend`, `plane/web` and `plane/live`, built from the fork (arm64, GitHub-hosted runners: the organisation's self-hosted runners do not take public repositories);
- `plane/admin` and `plane/space`, the upstream `vX.Y.Z` images copied under the fork tag, because the plane-ce chart uses one `planeVersion` for every component.

`plane/live` stays a fork build as long as the fork has its own editor marks (`pageComment`): the upstream live server's schema does not know them and would delete the marked text from the stored document, so an upstream sync must not move it back to the mirror.

The CI credentials come from security-iam-management (`configs/projects/plane`), the repositories from plane-infrastructure (`ecr.tf`). Every release goes to staging first, then to production, both from plane-infrastructure (its README, Staging and Upgrades):

1. Set `plane-ce.planeVersion` to the new tag in `charts/plane/values-staging.yaml`, merge and sync `plane-app-staging` (patch its `operation.sync`). The `plane-api-migrate-1` Job is an ArgoCD Sync hook that every sync recreates and runs, so no Job is deleted first; an app whose Job predates that hook needs two syncs, the first only removes the old Job. Production does not move: it renders `values.yaml` in another cluster.
2. Try the release at https://plane.staging.majelanx.com (VPN, same Google sign-in). Staging holds a copy of the production data from 2026-12-14, with GitHub, Slack, email and webhooks switched off.
3. Set the same tag in `charts/plane/values.yaml`, merge and sync `plane-app` on devops-shared-services the same way.

Upstream workflows stay in `.github/workflows` (deleting them would conflict at every upstream merge) but are disabled in the repository settings; only the fork's own `fork-images.yml` and `fork-migration-check.yml` are enabled.

## Fork settings

A setting or toggle of the fork (on or off for a project, a threshold, a small JSON object) goes in the `majelan_fork_settings` table rather than in a new column or table, so it ships with no migration. Each row holds a `key` and a JSON `value` for one scope: a workspace, a project or a work item, one row per scope and key. Read and write it with `plane.majelan.fork_settings`:

```python
from plane.majelan.fork_settings import get_setting, set_setting

set_setting(project, "epic_discovery", True)  # a Workspace, Project or Issue
get_setting(project, "epic_discovery", False)  # False while nothing is stored
```

A value belongs to the exact scope it was set on: a project does not inherit its workspace's value, so a caller that wants a fallback reads both. Rows go with their workspace, project or work item. Use a real column or table instead when the data is queried or filtered across many rows, needs a foreign key or an index of its own, or is user content rather than configuration. There is no API route or screen for these settings: the feature that owns a key adds its own.

## Documents

- Guides: [github-integration.md](github-integration.md), [slack.md](slack.md), [page-status.md](page-status.md), [page-comments.md](page-comments.md), [pages-api.md](pages-api.md), [cycles.md](cycles.md), [page-work-items.md](page-work-items.md), [epic-discovery.md](epic-discovery.md), [work-item-template.md](work-item-template.md). Design specs, one per feature: `docs/superpowers/specs/`.
- Reference: [upstream-patches.md](upstream-patches.md) (every patch to an upstream file, and why), [api-contract.md](api-contract.md) (what the official SDK and MCP server expect).
- Working notes for agents, not meant for reading: [plan.md](plan.md), [findings.md](findings.md), and the implementation plans in `docs/superpowers/plans/`.
