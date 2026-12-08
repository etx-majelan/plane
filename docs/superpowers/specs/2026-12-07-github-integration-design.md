# Design: GitHub integration in the majelanX fork

Status: approved, 2026-12-07. The user chose the feature list and the approach, and approved the items marked "my call", which the author settled.

## Intent

Plane's GitHub integration is a paid feature. It runs in `silo`, a separate service that only the Commercial Edition ships, and this Community Edition fork has neither silo nor any backend route of the old integration (the web leftovers under `apps/web/components/integration/` call `/api/integrations/`, which does not exist). We used the GitHub integration of our previous tracker and want the same in Plane: a work item shows the code work done for it (branches, pull requests, commits, CI, deployments), moves forward on its own as that work progresses, and a developer can create the work item's branch from Plane.

We build it ourselves inside the fork instead of buying the paid edition, which would mean leaving the fork (epics, initiatives, Celery on SQS, the nightly-stop fixes).

## Goals

1. A work item key (`PROJ-123`) in a branch name, a pull request title or body, or a commit message links that branch, pull request or commit to the work item. Only a key in the branch name or the pull request title drives state automation; a key in a body or a commit message links only.
2. A development panel on the work item (full page and peek view) shows branches, pull requests with their status (draft, open, approved, merged, closed), CI result of the head commit, requested reviewers and reviews, commit count, commits linked on their own, and the environments reached (staging, production) with their date.
3. A "Create branch" button in that panel: pick a repository (the project's repositories first), a type (`feat`, `fix`, `chore`, `docs`, `refactor`, `test`, `ci`), get an editable name `<type>/<KEY>-<slug-of-title>`, create it from the repository's default branch, then show its link and a checkout command.
4. Forward-only state automation, mapped per project: branch created or pull request opened, review requested, approved, merged, reached staging, reached production. A transition never moves a work item to an earlier state.
5. One bot comment per pull request, created when the first key is linked and edited afterwards, listing the linked work items with their links to Plane.
6. A successful GitHub deployment to a staging or production environment marks the work items whose commits it shipped.

## Non-goals

- Syncing GitHub issues with work items, in either direction: the organisation creates almost no GitHub issues.
- Smart commits (`#done`, `#comment` in commit messages).
- A check that flags pull requests without a Plane key (the user said no).
- Attributing actions to individual users (no Plane user ↔ GitHub login map): changes made by the integration are made by a bot user; GitHub people are shown by login.
- Badges on board and list cards. The panel is the only display.
- A v1 (API key) endpoint for development data, for the SDK, the MCP or Kiln.
- GitHub Enterprise Server, several GitHub organisations, several Plane workspaces.

## Anti-goals

- Reusing the upstream dead models (`plane.db.models.integration.github`) or adding migrations to `plane/db/migrations`.
- Exposing anything of Plane to the internet beyond the single webhook path.
- Any database access before the webhook signature is verified.
- Moving a work item backwards, or touching a work item that no key designates.
- Data-specific content (project keys, people, repository lists) in this public repository.

## Constraints

- Plane is VPN-only: `plane.majelanx.com` is served by the `internal` ALB group (plane-infrastructure `charts/plane/templates/ingress.yaml`). GitHub cannot reach it.
- Plane's RDS stops at 20:00 and starts at 06:30 Paris time on weekdays and stays stopped all weekend. API pods keep running (the readiness probe `/` never touches the database) but every database call fails. A pod restarted at night waits in `wait_for_db` until the morning.
- Celery runs on SQS (at-least-once delivery, 1 MiB per message, no remote control). Tasks must be idempotent and messages must carry ids, not payloads.
- Beat only reloads crontab entries within ±2 hours of the current UTC hour after a restart: any new daily crontab must run between 11:00 and 16:59 UTC (`apps/api/plane/tests/unit/bg_tasks/test_beat_schedule.py` enforces it).
- Fork code lives in `apps/api/plane/majelan` (app label `majelan`, its own migrations) and `apps/web/components/majelan`. Upstream files get small patches only, each listed in `docs/fork/README.md`. New files carry the majelanX copyright line and `SPDX-License-Identifier: AGPL-3.0-only`.
- Migrations are never applied without the user's explicit go-ahead (an ArgoCD sync of `plane-app` runs the migration Job; syncs are manual).
- Upstream already reads `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` for GitHub login. The integration's settings use other names.
- Plane sends its own outgoing webhooks on work item changes; Kiln consumes them. State changes made by the integration go through the normal activity path, so history and webhooks stay correct.

## Approaches considered

1. Inside the fork, GitHub App webhooks on one public path (chosen by the user). A Django module in `plane.majelan` receives the webhooks of a GitHub App, stores development data in its own tables, moves work items through the ORM, and serves the panel to the web app. Everything stays in one codebase, events arrive in real time, and no Plane API key or rate limit is involved. Cost: one Plane path is reachable from the internet, and the fork grows (in its own folder).
2. Inside the fork, polling GitHub every 5 minutes. Same module and nothing exposed; after a night stop, polling picks up where it left off. Cost: up to 5 minutes of delay and more code to detect what changed.
3. A separate service. It keeps Plane private and closer to upstream, but the panel still needs the fork change and a place to store data, so two codebases, an API key on a hand-made bot user, and the public API's 60 requests per minute.

GitHub Actions were ruled out: a workflow in every repository, events lost while the database is stopped, and nothing to serve the branch button.

## GitHub App

One GitHub App owned by the `etx-majelan` organisation, created by an org owner, installed on all repositories (new repositories are covered without a step).

- Permissions: Contents read and write (branch creation; read gives `push`, `create`, `delete` events), Pull requests read and write (the bot comment), Checks read, Commit statuses read, Deployments read, Metadata read.
- Contents write is what the branch button costs: the App can push to any branch that rulesets do not protect, in every repository. Its private key lives only in Secrets Manager and the Plane pods' Secret. The user approved this permission.
- Events: `pull_request`, `pull_request_review`, `create`, `delete`, `push`, `check_suite`, `deployment_status`.
- Webhook URL: the public path below; a webhook secret.
- Settings (env, from Secrets Manager): `MX_GITHUB_APP_ID`, `MX_GITHUB_APP_PRIVATE_KEY` (base64 of the PEM), `MX_GITHUB_WEBHOOK_SECRET`, `MX_GITHUB_ORG` (`etx-majelan`), `MX_GITHUB_WORKSPACE_SLUG` (the one Plane workspace the organisation maps to). With `MX_GITHUB_APP_ID` unset the whole module is off: the webhook answers 404, the panel and the settings tab are hidden.
- The installation id is looked up with the App JWT (`GET /orgs/{org}/installation`) and cached; installation tokens are cached until a few minutes before expiry.

## Receiving events

- Route: `POST /api/majelan/github/webhook/`, no session, no CSRF, no authentication other than the signature.
- The view verifies `X-Hub-Signature-256` (HMAC-SHA256 of the raw body with the webhook secret, constant-time compare) before anything else; a bad or missing signature answers 401. Events outside the subscribed list answer 202 and are dropped.
- It then stores a `GithubDelivery` row keyed by `X-GitHub-Delivery` (the GUID stays the same on redelivery), ignoring a duplicate, enqueues `process_github_delivery(id)` and answers 202. If the database is unreachable it answers 503 and stores nothing.
- Night replay: a periodic task (interval schedule, every 15 minutes, my call) lists the App's deliveries (`GET /app/hook/deliveries`, JWT) back to the oldest one not yet known, at most 3 days (GitHub's redelivery window, which covers a weekend stop of about 58.5 hours), and asks GitHub to redeliver (`POST /app/hook/deliveries/{id}/attempts`) each failed delivery whose GUID has no row. The builder checks that beat's ±2 hour filter applies to crontab entries only, so an interval entry is loaded at any hour.
- Processing is idempotent: a delivery is processed once (row status), and object snapshots older than the stored one (by the payload's `updated_at`) do not overwrite it, since redelivered events arrive out of order.
- Deliveries are purged after 30 days by a daily task scheduled inside the 11:00-16:59 UTC window.

## Key detection

- Pattern: `\b([A-Za-z][A-Za-z0-9]{0,11})-(\d+)\b` (Plane identifiers are at most 12 characters), upper-cased, then kept only if that project identifier exists in the workspace and the sequence exists in that project. Anything else (`UTF-8`, `SHA-256`, unknown keys) is ignored.
- Automation links: keys in the branch name (pull request head ref or `create` event) and in the pull request title. Link-only: keys in the pull request body and in commit messages. A key found both ways is an automation link.
- Fallback (my call): a key whose identifier is not a Plane project is looked up by exact `external_id` among work items with `external_source = "jira"`. Checked on 2026-12-07 in the database: the import from the previous tracker kept every project's keys and numbers, except one project imported under a new identifier with new numbers; this fallback resolves that project's old keys, still present in branches and pull request titles. No project reuses an old key with different numbers, so a plain key never points to the wrong work item.
- Renovate pull requests carry no key and link nothing.
- In the repositories listed in `MX_GITHUB_LINK_ONLY_REPOSITORIES` (full names, comma-separated, set in plane-infrastructure), every key links only and never moves a work item. The list holds the repositories where agents open pull requests for work items they already move themselves: without deployments there, the 90-day rule would complete those work items at merge. The author cannot tell agent pull requests apart, since agents use an account that people also use.
- Pull requests from forks (`head.repo` differs from the base repository) are ignored entirely: anyone can open one on a public repository, and its title must not move internal work items.

## Public repositories (my call)

The organisation has public repositories (this fork among them). On a public repository the integration links and automates as usual for pull requests from the repository itself (only people with write access can push branches there), but never posts the bot comment, which would publish work item titles. The repository's visibility is stored and refreshed from the payloads.

## Data model (app `plane.majelan`, new tables)

Names below are descriptive; the builder picks the class names, avoiding a clash with the upstream `GithubRepository` model in imports.

- `GithubDelivery`: `guid` (unique), `event`, `action`, `payload` (JSON), `received_at`, `processed_at`, `error`.
- Repository: GitHub id (unique), `full_name`, `default_branch`, `html_url`, `archived`.
- Branch: repository, `name` (unique per repository), `html_url`, `created_at`, `deleted_at`.
- Pull request: repository, `number` (unique per repository), `title`, `html_url`, `state` (`draft`, `open`, `merged`, `closed`), `author_login`, `head_ref`, `head_sha`, `merge_commit_sha`, `merged_at`, `requested_reviewers` (JSON logins), `reviews` (JSON, latest state per reviewer), `checks_conclusion` for `head_sha` (`success`, `failure`, `pending`, none), `commits_count`, `github_updated_at`, `bot_comment_id`.
- Commit: repository, `sha` (unique per repository), first line of the message, `author_login`, `html_url`, `committed_at`. Only commits whose message carries a key are stored.
- Work item link: `issue` FK, one of branch, pull request or commit (nullable FKs, exactly one set), `automation` (bool), `created_at`; unique per (issue, target).
- Deployment: repository, `environment` (raw name), `stage` (`staging` or `production`), `sha`, `ref`, `html_url` (the run or the deployment's log URL), `deployed_at`.
- Work item stage: `issue` FK, `stage`, `deployment` FK, `reached_at`; unique per (issue, stage), first time only.
- Project settings: `project` (one-to-one), `repositories` (many-to-many to Repository, used to order the branch dialog), `state_mapping` (JSON: event name → state id or null).

All fork models follow the existing `plane.majelan` conventions (`BaseModel`, soft delete where the app uses it). Development rows of a deleted work item are left in place and not shown.

## State automation

- Events and their default target, per project (my call): `opened` (branch created with a key, or pull request opened, draft included) → the first state of the `started` group; `review_requested` (review requested, or draft marked ready) → none; `changes_requested` (a review asks for changes; added 2026-12-08) → none; `approved` (every latest review approves, at least one) → none; `merged` → none; `staging` → none; `production` → the first state of the `completed` group. Admins change any of them in project settings; none means no change.
- Forward only: a target applies only if it is later than the current state, comparing state groups in the order `backlog`, `unstarted`, `started`, `completed`, then `sequence` inside a group. `triage` counts as earliest. A work item in `cancelled` is never touched. Two exceptions (added 2026-12-08) follow review rounds: `changes_requested` moves a work item back from the state mapped to `approved`, and `review_requested` moves it back from the state mapped to `changes_requested`.
- Only automation links trigger transitions, for every work item the branch or pull request links. Deployments apply `staging` and `production` to work items linked through automation links of the shipped pull requests and branches.
- Repositories without deployments (my call): when a pull request merges in a repository that has no production deployment in the last 90 days, the `production` target is applied as well as `merged`, so work items of repositories that never deploy through GitHub still reach the completed state. "Has a production deployment" is a field of the repository, set from `deployment_status` events and, the first time the integration sees a repository, seeded from GitHub's deployment list (`GET /repos/{o}/{r}/deployments`, environments classified as below, created in the last 90 days, default branch or tag). Without the seed, every merge would complete its work items until the repository's first recorded deployment after go-live.
- A transition is written as the bot user, through the same code path as a work item update in the app (the issue activity task), so history rows and Plane's outgoing webhooks are produced. The bot user is created by a data migration (`is_bot=True`, display name "GitHub").

## Deployments

- Source: `deployment_status` events with state `success`. GitHub Actions creates a deployment for every job that declares an `environment:`, which many of our workflows already do.
- Stage from the environment name: production if it matches `(^|[-_])(production|prod)$`, staging if it matches `(^|[-_])staging$`, both case-insensitive; anything else is ignored. Overridable through `MX_GITHUB_PRODUCTION_ENV_REGEX` and `MX_GITHUB_STAGING_ENV_REGEX`.
- Ref filter: only deployments whose `ref` is the repository's default branch or a tag count; jobs running on pull request branches (for example `terraform plan` jobs that use a CI environment for credentials) are ignored.
- Shipped commits: compare the previous counted deployment of the same repository and stage with this one (`GET /repos/{o}/{r}/compare/{prev}...{sha}`, paginated). If the comparison says the new sha is behind (a rollback), nothing is marked or unmarked. The first deployment of a repository and stage is a baseline and marks nothing.
- What a deployment marks: every work item keyed in a commit message of the range, or linked (either way) to a stored pull request whose `merge_commit_sha` is in the range, gets its stage row and shows the environment in the panel. Only work items that are automation links of those pull requests (or of their branches) get the `staging` or `production` state transition. Squash merges copy branch commit messages, and sometimes the pull request body, into the merged commit, so link-only keys appear in most ranges: they get the stage row, never the transition.
- Known limit, written in the panel's tooltip: for services deployed by ArgoCD, a successful workflow job means the release was handed over, not that the pods run it.

## Bot comment on pull requests

- Created on the first linked key, then edited in place (`bot_comment_id`); never deleted. Content: one line per linked work item, `KEY-N title` linking to `https://<plane host>/<workspace>/browse/KEY-N/`, automation links first. The Plane host comes from the existing `WEB_URL` setting.
- Written through the installation token, so it appears as the App.

## API for the web (session auth, `plane.majelan.app.urls`)

- `GET /api/workspaces/<slug>/projects/<pid>/issues/<id>/development/`: branches, pull requests, commits, stages, and whether the integration is configured.
- `POST /api/workspaces/<slug>/projects/<pid>/issues/<id>/development/branches/` `{repository_id, name}`: creates the ref from the default branch head with the installation token; 409 if it exists, 400 for an invalid ref name. Admins and members only. The new branch is linked right away (automation link), without waiting for the `create` event.
- `GET /api/workspaces/<slug>/github/repositories/`: repositories of the installation (cached a few minutes), for the dialog and the settings.
- `GET` and `PATCH /api/workspaces/<slug>/projects/<pid>/github/`: project settings (repositories, state mapping). `PATCH` for project admins.

## Web UI

- Development panel: a new collapsible in the work item widgets (full page and peek view), shown when the integration is configured. Sections: pull requests (state badge, CI icon, reviewers, commit count, link), branches without a pull request, commits, stages (staging and production chips with date and link). A "Create branch" action in the panel header.
- Create branch dialog: repository picker (project repositories first, then search over all), type select, editable name, create; on success the branch link and `git fetch origin && git switch <name>` with a copy button.
- Project settings, GitHub tab (admins): repositories of the project, and the state mapping table (one row per event, a state picker or "no change").
- Strings in `packages/i18n` (`en`, `fr`).
- Upstream patches expected: the widget type list (`packages/types/src/issues/issue.ts`), `issue-detail-widget-collapsibles.tsx` and the action buttons, the project settings tab list and route. Each goes into `docs/fork/README.md`.

## Infrastructure (other repositories)

- `plane-infrastructure`: a Secrets Manager secret for the App settings (value put by hand, Terraform only creates the secret); the env entries in `values.yaml` through the existing ExternalSecret; a second Ingress on the `internet-facing` ALB group with one host (proposed `plane-github.majelanx.com`) and one `Exact` path, `/api/majelan/github/webhook/`, to the API service. Optional: a listener rule source-IP condition with GitHub's `hooks` ranges (`GET https://api.github.com/meta`) if they fit the ALB limit of condition values; the signature check is the protection either way. README updated.
- `majelan-clusters-eks`: the ACM certificate and DNS for the new host, as for `plane.majelanx.com`.
- GitHub: the App, created and installed by an org owner, its private key and webhook secret put into the secret.

## Delivery order

1. Backend core: settings and on/off switch, App auth, webhook view, deliveries, processing task, night replay, key detection, repositories, branches, pull requests, commits, links, bot comment. Tests.
2. State automation, bot user migration, project settings endpoints. Tests.
3. Deployments. Tests.
4. Web: panel, branch dialog, settings tab.
5. Infrastructure and the GitHub App; fork release tag; deployment after the user's go-ahead for the migrations.
6. `docs/fork/README.md` (feature list, upstream patches, the line saying GitHub sync is not part of the repository) and plane-infrastructure's README, in the same changes.

## Go-live (my call)

No import of existing pull requests, branches or commits: an open pull request appears at its next event (push, review, check), which comes quickly for active work. The only seed is the per-repository deployment flag above, which never changes a work item state.

## Left to the builder

- Whether a link disappears when its key is edited out of a pull request title or body.
- Whether guests see the panel (read-only) or not.
- Class and table names, and how to model the one-of link target.
- Pagination and stop condition of the delivery listing; the redelivery rate.
- Exact panel layout, icons and empty states, following the existing widgets.
- Caching of the installation token and repository list (Django cache is Valkey).
- Whether `check_suite` alone gives a usable CI result for our workflows or `status` events are needed too, after looking at a few repositories.
- Slug rules for branch names (length cap, accents).
