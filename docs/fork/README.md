# majelanX fork of Plane Community Edition

This repository is an independent fork of [makeplane/plane](https://github.com/makeplane/plane), maintained by majelanX for its own self-hosted tracker. It is not affiliated with, endorsed by or supported by Plane Software, Inc. The code stays under the AGPL-3.0 license of the upstream project.

## What the fork adds

Plane Community Edition lacks features we need, and the fork adds them:

- work item types, built on the `IssueType` and `ProjectIssueType` models that upstream already ships;
- epics: a per-project `Epic` work item type (`is_epic`), turned on with the project `epics` feature or by creating a type named `Epic` (project admins only), with child work items and progress;
- initiatives: workspace-level groups of projects, work items and epics, with their own labels and progress;
- a GitHub integration through a GitHub App of our own (Plane's integration runs in `silo`, which only the paid edition ships): a work item key in a branch name, a pull request or a commit message links them to the work item, and pull request reviews, merges and deployments move the work item through the project's states. See [github-integration.md](github-integration.md);
- a status on project pages (Draft, In review, Changes requested, Approved, Rejected) that moves the work items named in the page title, with reviewers who approve or request changes like a pull request, and a Pages section on each work item listing the pages that cite it. See [page-status.md](page-status.md);
- inline comments on project pages: select a passage and open a thread, mention people (Plane notification and Slack direct message), and a page with open threads cannot be approved. See [page-comments.md](page-comments.md);
- custom work item properties, with options and per-item values (planned, not built yet);
- worklogs (time tracking) (planned, not built yet).

Smaller changes, each described in [upstream-patches.md](upstream-patches.md):

- an SSO login reactivates the person's suspended workspace and project memberships, so people pre-created as suspended join at their first login;
- membership changes send a `project_member` webhook event, which upstream never sends;
- a read-only v1 route lists a work item's subscriber emails, and the v1 work item list accepts the PQL subset the Plane MCP server sends for epics;
- Celery can use Amazon SQS as its broker (`AMQP_URL` starting with `sqs://`);
- the daily beat tasks run in the afternoon (UTC), and the API waits for the database at start, for deployments whose database stops at night;
- the web and admin apps serve without Caddy's per-IP rate limit, and the admin URL works behind a plain ingress.

The design of epics and initiatives is in [the spec](../superpowers/specs/2026-12-04-epics-initiatives-design.md), the GitHub integration's in [its spec](../superpowers/specs/2026-12-07-github-integration-design.md), the page status's in [its spec](../superpowers/specs/2026-12-08-page-status-design.md), the page reviewers' in [its spec](../superpowers/specs/2026-12-11-page-reviewers-design.md), and the page comments' in [its spec](../superpowers/specs/2026-12-09-page-comments-design.md).

The API follows the paths and payloads of the official [plane-python-sdk](https://github.com/makeplane/plane-python-sdk) v0.3.3 and [plane-mcp-server](https://github.com/makeplane/plane-mcp-server) v0.3.7, so both work against this server without changes. See [api-contract.md](api-contract.md).

The Jira import is not part of this repository.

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
- when the change patches an upstream file, add or update its line in [upstream-patches.md](upstream-patches.md), and update this folder's documents in the same commit when the change makes them wrong.

A merged change reaches production through a release (below), then a deployment in the infrastructure repository.

## Releases and images

A tag `vX.Y.Z-mx.N` on `main` (`X.Y.Z` = the upstream tag `main` is based on, `N` = the fork release) runs `.github/workflows/fork-images.yml`, which pushes to ECR in shared-services (`822365211807.dkr.ecr.eu-west-3.amazonaws.com`):

- `plane/backend`, `plane/web` and `plane/live`, built from the fork (arm64, GitHub-hosted runners: the organisation's self-hosted runners do not take public repositories);
- `plane/admin` and `plane/space`, the upstream `vX.Y.Z` images copied under the fork tag, because the plane-ce chart uses one `planeVersion` for every component.

`plane/live` stays a fork build as long as the fork has its own editor marks (`pageComment`): the upstream live server's schema does not know them and would delete the marked text from the stored document, so an upstream sync must not move it back to the mirror.

The CI credentials come from security-iam-management (`configs/projects/plane`), the repositories from plane-infrastructure (`ecr.tf`). Deploying a release means setting `planeVersion` to the new tag in plane-infrastructure and syncing `plane-app` (see its README).

Upstream workflows stay in `.github/workflows` (deleting them would conflict at every upstream merge) but are disabled in the repository settings; only `fork-images.yml` is enabled.

## Documents

- [github-integration.md](github-integration.md): how the GitHub integration links and moves work items, and how to configure it.
- [page-status.md](page-status.md): how a page's status moves the work item named in its title, and its project settings.
- [page-comments.md](page-comments.md): inline comment threads on pages, their notifications, the Slack app setup and the two-release rule.
- [upstream-patches.md](upstream-patches.md): every patch to an upstream file, and why.
- [plan.md](plan.md): scope, decisions and phases.
- [findings.md](findings.md): facts checked while planning (upstream layout, trademark status, the Hangar fork).
- [api-contract.md](api-contract.md): the endpoints and payloads the official SDK and MCP server expect.
