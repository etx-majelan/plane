# majelanX fork of Plane Community Edition

This repository is an independent fork of [makeplane/plane](https://github.com/makeplane/plane), maintained by majelanX for its own self-hosted tracker. It is not affiliated with, endorsed by or supported by Plane Software, Inc. The code stays under the AGPL-3.0 license of the upstream project.

## What the fork adds

Plane Community Edition lacks features we need, and the fork adds them:

- work item types, built on the `IssueType` and `ProjectIssueType` models that upstream already ships;
- epics: a per-project `Epic` work item type (`is_epic`), turned on with the project `epics` feature or by creating a type named `Epic` (project admins only), with child work items and progress;
- initiatives: workspace-level groups of projects, work items and epics, with their own labels and progress;
- custom work item properties, with options and per-item values (planned, not built yet);
- worklogs (time tracking) (planned, not built yet).

The design of epics and initiatives is in [the spec](../superpowers/specs/2026-12-04-epics-initiatives-design.md).

The API follows the paths and payloads of the official [plane-python-sdk](https://github.com/makeplane/plane-python-sdk) v0.3.3 and [plane-mcp-server](https://github.com/makeplane/plane-mcp-server) v0.3.7, so both work against this server without changes. See [api-contract.md](api-contract.md).

GitHub synchronisation and the Jira import are not part of this repository.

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
- `apps/api/plane/api/urls/__init__.py`: appends `plane.majelan.api.urls` to the v1 API routes (`/api/v1/workspaces/<slug>/features/`, `/api/v1/workspaces/<slug>/projects/<id>/features/`, `/api/v1/workspaces/<slug>/projects/<id>/work-item-types/`, `/api/v1/workspaces/<slug>/projects/<id>/epics/` with `<epic_id>/` and `<epic_id>/issues/`, and `/api/v1/workspaces/<slug>/initiatives/` with `labels/`, `labels/<label_id>/`, `<initiative_id>/`, and the `projects/`, `work-items/`, `epics/` and `labels/` links of an initiative).
- `apps/api/plane/api/urls/__init__.py`: includes `plane.majelan.subscribers`, a read-only v1 route `work-items/<id>/subscribers/` listing a work item's subscriber emails.
- `apps/api/plane/app/views/project/member.py`, `app/views/project/invite.py`, `app/views/workspace/invite.py` and `plane/majelan/sso.py`: one `notify_membership(...)` call after a `bulk_create` or `.update()` on memberships. Plane sends no webhook when membership changes; `plane.majelan.members` sends a `project_member` event (`data`: `project_id`, `project_identifier`, both null for a workspace-level change) to the workspace's webhooks subscribed to project events. Kiln uses it to show each person the tickets of their projects. Saves and deletes go through signals; these calls cover the writes that skip them. A new bulk membership write upstream needs the same call.
- `apps/api/plane/api/views/issue.py`: the v1 work item list (`IssueListCreateAPIEndpoint.get`) accepts the PQL subset the Plane MCP sends to list epics and epic children, parsed by `plane.majelan.pql`: `type = "<uuid>"` and `childOf("KEY-N")`, joined by `AND`. Any other `pql`, or `pql` sent with `filters`, keeps the upstream 400.
- `apps/api/migrations_lockfile.txt`: a `majelan:` line naming the latest migration of `plane.majelan` (initiatives and their links and labels). `makemigrations` writes it; keep it when merging an upstream tag that changes the `db:` line.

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
