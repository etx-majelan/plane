# GitHub integration: web and go-live implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show a work item's GitHub activity in a development panel, create its branch from Plane, let project admins map events to states, then expose the webhook path to GitHub and put the integration in production.

**Architecture:** Fork-only web code under `apps/web/components/majelan/github/` reads the session endpoints of the backend plan (Task 10) with SWR, and is mounted by one line in the upstream widget list and one entry in the project settings tabs. The infrastructure adds a Secrets Manager secret, a second Ingress on the `internet-facing` ALB group carrying the single webhook path, and an ACM certificate for its host. Go-live is a manual, ordered task run with the user.

**Tech Stack:** React + MobX + SWR (already in `apps/web`), `@plane/blocks`, `@makeplane/propel`, `@plane/i18n`; Terraform, Helm, ExternalSecrets, AWS Load Balancer Controller.

**Spec:** `docs/superpowers/specs/2026-12-07-github-integration-design.md`. Backend: `docs/superpowers/plans/2026-12-07-github-integration-backend.md`.

**Branches:** `feat/github-integration-web` from `feat/github-integration-backend`, draft PR based on it. Infrastructure: one branch and PR in `plane-infrastructure`, one in `majelan-clusters-eks`.

**Deviations from the spec:**

- The panel keeps its open/closed state in the component (`useState(true)`), not in the store's open widgets: `TWorkItemWidgets` (`packages/types/src/issues/issue.ts`) and `action-buttons.tsx` are not patched. "Create branch" sits in the panel's own header.
- The GitHub settings tab is listed in every project, module on or off: the tab list is static constants and only the API knows whether the module is configured. When off, the page says so.
- Guests do not see the panel (the development GET answers them 403). The spec left this to the builder.

## Global Constraints

- New files start with the fork header (`.ts`/`.tsx` as in `apps/web/services/majelan/epic.service.ts`, `.tf` and YAML with `#`):
  ```
  Copyright (c) 2026-present majelanX and contributors
  SPDX-License-Identifier: AGPL-3.0-only
  See the LICENSE file for details.
  ```
- TypeScript field names are the backend's JSON names, unchanged (snake_case: `branch_suffix`, `approved`, `automation`, `checks_conclusion`, `repository_ids` as numbers, `state_mapping`).
- Every upstream file touched gets a line in `docs/fork/README.md`, list "Patches to upstream files", in the same commit (existing entries to copy: l.47 types index, l.50 features_epics tab, l.54 work-item strings).
- Strings in `packages/i18n/src/locales/{en,fr}/` only. Never touch `packages/i18n/locales` (a symlink the container's git shows as deleted). Never `git add -A` or `commit -a`.
- The container's PostToolUse hook runs prettier on edited `.ts/.tsx/.json/.yaml`. In this repo run oxfmt on the touched files afterwards. In `plane-infrastructure`, edit `charts/plane/**` through Bash (`python3`), never Edit/Write (prettier turns `{{ }}` into `{ { } }`), and `git diff | grep -n '{ {\|} }'` must print nothing.
- No organisation data in this public repository: no account id, ARN, Secrets Manager path, workspace slug, repository or project key. The plan writes `<placeholder>`. Before each commit here, `grep -rnE '<account id>|amazonaws\.com|<IRSA role name>'` on the staged files prints nothing (both values are in plane-infrastructure's `check.sh`; a plain `grep`, since `git grep` skips untracked files).
- Commits: Conventional Commits, English, `Co-Authored-By` trailer, scopes from `git log` (`feat(web)`, `docs(fork)`). Commit through `run-on auto git commit -F .git/MX_COMMIT_MSG` (the husky hook needs pnpm). `plane-infrastructure` PR titles must use one of `chart`, `ci`, `infra`, `deps` (its `pr-lint.yml`); `majelan-clusters-eks` uses `feat(projects):`.
- No migration is applied, no ArgoCD sync started, no secret value written without the user's go-ahead in Task 7.

### Running checks

- Frontend, once per session: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane && pnpm install --frozen-lockfile'`. Then:
  - types: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane && pnpm turbo run check:types --filter=web'` (exit 0);
  - lint: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane/apps/web && pnpm check:lint'` (no new error);
  - format: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane && pnpm exec oxfmt <touched files>'`, then `git diff`.
- There is no web test runner: each web task ends with a click-through whose expected screens are written in the task. Stack: the API from the backend plan's test compose with a seeded workspace and `MX_GITHUB_*` set to a test App (or the backend mocked by the `run` skill), web with `pnpm dev`.
- Chart: `run-on auto 'cd /Users/abusutil/github/Infrastructure/plane-infrastructure/charts/plane && helm dependency build && bash tests/check.sh'` prints `chart checks passed`.

## Review Focus

1. Module off (`configured: false`, or every endpoint but the development GET answering 404): no panel, no request loop, no toast, and the settings page says "not configured". Click-through in Tasks 1 and 3.
2. A guest opening a work item in the full page or the peek view: the 403 hides the panel silently, SWR does not retry. Click-through in Task 1.
3. Branch creation answering 409 (exists) or 400 (invalid name, unknown repository): the dialog stays open with the name editable and shows the server's reason; a double click sends one POST. Click-through in Task 2.
4. The webhook Ingress joins an ALB group other services use: their rules must not change, nothing but the one `Exact` path may be public, and Plane's main Ingress stays internal. `check.sh` in Task 5, `kubectl describe ingress` in Task 7.
5. Every ExternalSecret of the chart extracts every entry of `secretsManager`: if `plane-app` is synced before the new secret has a value, `plane-app-keys` and `plane-app-env` stop refreshing. Order and `kubectl get externalsecret -n plane` (all `Ready=True`) in Task 7.

---

### Task 1: Types, service and the development panel

**Files:**

- Create: `packages/types/src/majelan/github.ts`, `apps/web/services/majelan/github.service.ts`, `apps/web/components/majelan/github/development-panel.tsx`, `apps/web/components/majelan/github/development-lists.tsx`
- Modify: `packages/types/src/index.ts` (add `export * from "./majelan/github";` after `./majelan/initiative`), `apps/web/components/issues/issue-detail-widgets/issue-detail-widget-collapsibles.tsx` (render the panel last, same props as the other collapsibles), `packages/i18n/src/locales/{en,fr}/work-item.json` (top-level `development`), `docs/fork/README.md`

**Interfaces:**

- Consumes: backend Task 10 endpoints and bodies.
- Produces, in `packages/types/src/majelan/github.ts`:
  - `TGithubAutomationEvent = "opened" | "review_requested" | "approved" | "merged" | "staging" | "production"`;
  - `TGithubPullRequest` (`id: string`, `repository: string`, `number: number`, `title`, `html_url`, `state: "draft" | "open" | "merged" | "closed"`, `approved: boolean`, `checks_conclusion: "success" | "failure" | "pending" | null`, `requested_reviewers: string[]`, `reviews: Record<string, string>`, `commits_count: number`, `author_login`, `head_ref`, `merged_at: string | null`, `automation: boolean`), `TGithubBranch`, `TGithubCommit`, `TGithubStage` (fields of Task 10), `TGithubDevelopment` (`configured: boolean`, `branch_suffix: string`, and the four lists);
  - `TGithubRepository` (`id: number`, `full_name`, `default_branch`, `private: boolean`), `TGithubProjectSettings` (`repository_ids: number[]`, `state_mapping: Record<TGithubAutomationEvent, string | null>`).
- Produces `GithubService` (extends `APIService` like `epic.service.ts`): `getDevelopment(ws, projectId, issueId): Promise<TGithubDevelopment>`, `createBranch(ws, projectId, issueId, {repository_id, name}): Promise<{name: string; html_url: string}>`, `getRepositories(ws): Promise<TGithubRepository[]>`, `getProjectSettings(ws, projectId)`, `updateProjectSettings(ws, projectId, Partial<TGithubProjectSettings>)`. Each rethrows `error?.response` (body and status) so callers read `status` and `error`.
- Produces `WorkItemDevelopmentPanel({workspaceSlug, projectId, issueId, disabled, issueServiceType})` and the SWR key `githubDevelopmentKey(issueId) = ["MX_GITHUB_DEVELOPMENT", issueId]`, used by Task 2 to `mutate`.

- [ ] **Step 1: Types, service and strings.** Strings under `development`: title, empty state, section titles (pull requests, branches, commits, environments), the four pull request states and "approved", CI tooltips (success, failure, pending), "requested", "{count} commits", "Create branch", the deployment tooltip of the spec ("for services deployed by ArgoCD, a successful job means the release was handed over, not that the pods run it"). `fr` translated, same keys.
- [ ] **Step 2: Panel.** SWR as in `components/majelan/initiatives/work-item-initiatives.tsx`, options `{shouldRetryOnError: false, revalidateOnFocus: false}`. Render nothing while loading, on any error (403 included) and when `configured` is false. Otherwise an `EntityDetailWidgetSection` (`@plane/blocks/entity-detail`, as `issue-detail-widgets/links/root.tsx`) titled `development.title`, `count` = pull requests + branches + commits, `actions` = the "Create branch" button when `!disabled` (it opens Task 2's dialog; until then, a no-op), children `DevelopmentLists`: pull requests (repository#number link opening in a new tab, title, state badge with "approved" when `approved`, CI icon from `checks_conclusion`, reviewers, `{count} commits`), branches, commits (short sha link, first line, author), stages (one chip per stage with environment, date and link, the tooltip on the chip). Empty lists are not drawn; all four empty shows the empty-state line. Icons from `@makeplane/propel/icons` (`Github` for the header). Automation links and link-only links look the same.
- [ ] **Step 3: Mount it** in `issue-detail-widget-collapsibles.tsx`, after the attachments collapsible, not behind `hideWidgets`. One import and one element; add the patch line to `docs/fork/README.md`.
- [ ] **Step 4: Checks:** types, lint, oxfmt (Running checks). Expected: exit 0, no new lint error, no unrelated diff.
- [ ] **Step 5: Click-through.** Module on, a work item with a stored pull request, a branch and a commit: the panel shows them in the full page and in the peek view. Same work item as a guest: no panel, one 403 in the network tab, no retry within a minute. `MX_GITHUB_APP_ID` unset: no panel, no error.
- [ ] **Step 6: Commit** `feat(web): show a work item's GitHub activity`.

### Task 2: Create branch dialog

**Files:**

- Create: `apps/web/components/majelan/github/create-branch-modal.tsx`
- Modify: `apps/web/components/majelan/github/development-panel.tsx` (open the modal), `packages/i18n/src/locales/{en,fr}/work-item.json` (`development.create_branch.*`)

**Interfaces:**

- Consumes: `GithubService.getRepositories`, `createBranch`, `getProjectSettings` (Task 1), `githubDevelopmentKey`; `useIssueDetail(issueServiceType)` → `fetchIssue(ws, projectId, issueId)` and `fetchActivities(ws, projectId, issueId)`.
- Produces: `CreateBranchModal({isOpen, onClose, workspaceSlug, projectId, issueId, branchSuffix, issueServiceType})`.

- [ ] **Step 1: Strings:** dialog title, repository, type, name, create, cancel, "Branch created", "Run in your clone:", copy, copied, and the error texts for 400, 409 and any other failure.
- [ ] **Step 2: Implement.** `Dialog`, `DialogContent` from `@makeplane/propel/components/dialog`; `copyTextToClipboard` from `@plane/utils`. Repository picker: `Select` from `@plane/blocks/select` with search, the project's `repository_ids` first, then the other repositories by `full_name`; no default selection. Type: `feat` (default), `fix`, `chore`, `docs`, `refactor`, `test`, `ci`. Name: a text input filled with `<type>/<branch_suffix>` and rewritten when the type changes until the user edits it. Create is disabled until a repository is picked and the name is not blank, and while the request runs. On 201: show the `html_url` link and `git fetch origin && git switch <name>` with a copy button, then `mutate(githubDevelopmentKey(issueId))`, `fetchIssue(...)`, `fetchActivities(...)` (the backend may have moved the state). On 400 or 409: keep the form, show the matching message under the name field (409: "This branch already exists in the repository"), with the server's `error` text when there is one.
- [ ] **Step 3: Checks:** types, lint, oxfmt.
- [ ] **Step 4: Click-through** with a test repository of the test App: create `feat/<suffix>`, see the link and the command, the branch in the panel, the state and an activity row from the GitHub bot user. Create it again: the 409 message, the dialog still open. Name `a b`: the 400 message. Double click on Create: one POST in the network tab.
- [ ] **Step 5: Commit** `feat(web): create a work item's branch from Plane`.

### Task 3: Project settings, GitHub tab

**Files:**

- Create: `apps/web/app/(all)/[workspaceSlug]/(settings)/settings/projects/[projectId]/features/github/page.tsx` and `header.tsx` (modelled on `features/epics/`), `apps/web/components/majelan/github/project-settings.tsx`
- Modify: `packages/constants/src/settings/project.ts` (entry in `PROJECT_SETTINGS` and in `GROUPED_PROJECT_SETTINGS[EXECUTION]`, project admin access), `packages/types/src/settings.ts` (`TProjectSettingsTabs`, l.30-34), `apps/web/components/settings/project/sidebar/item-icon.tsx` (`Github` icon), `apps/web/app/routes/core.ts` (route next to the epics one, l.343-370), `packages/i18n/src/locales/{en,fr}/project-settings.json` (`project_settings.github.*`), `docs/fork/README.md` (one line per upstream file, as the epics tab entry)

**Interfaces:**

- Consumes: `GithubService.getProjectSettings`, `updateProjectSettings`, `getRepositories`; `TGithubAutomationEvent`; `StateSelect` (`components/dropdowns/state/state-select.tsx`).
- Produces: `ProjectGithubSettings({workspaceSlug, projectId})`, and in the same file the ordered `GITHUB_AUTOMATION_EVENTS: TGithubAutomationEvent[]` (`opened`, `review_requested`, `approved`, `merged`, `staging`, `production`).

- [ ] **Step 1:** Find every place the tab type is consumed: `git grep -n TProjectSettingsTabs -- apps packages` (never a recursive grep on the SSHFS mount), and add the `github` key wherever the epics key appears.
- [ ] **Step 2: Implement.** Repositories: `Select` (multiple, with search) over `getRepositories`. State mapping: one row per event of `GITHUB_AUTOMATION_EVENTS` with a label and a hint (strings), a `StateSelect` of the project's states plus a "No change" option mapped to `null`. Each change sends a `PATCH` with only the changed field, then revalidates; an error shows a toast and restores the previous value. When the GET answers 404 (module off or wrong workspace), the page shows `project_settings.github.not_configured` and nothing else.
- [ ] **Step 3: Checks:** types, lint, oxfmt.
- [ ] **Step 4: Click-through:** the tab appears under Execution; pick two repositories and map `merged` to a `completed` state, reload, values kept; the two repositories come first in Task 2's picker. As a member: the tab is not listed. Module off: the "not configured" page.
- [ ] **Step 5: Commit** `feat(web): map GitHub events to states in project settings`.

### Task 4: Fork docs and the web PR

**Files:**

- Modify: `docs/fork/README.md` (the GitHub integration item of "What the fork adds" now mentions the panel, the branch dialog and the settings tab), `docs/fork/plan.md` (GitHub integration: web done)

- [ ] **Step 1:** `grep -n -i "github" docs/fork/README.md docs/fork/plan.md` and fix every line now false; check the patches list names each upstream file of Tasks 1 and 3.
- [ ] **Step 2:** Types and lint once more on the whole branch, then the organisation-data grep of Global Constraints.
- [ ] **Step 3: Commit** `docs(fork): document the GitHub integration web`, push, open a draft PR based on `feat/github-integration-backend`, listing the click-throughs done and any not done.

### Task 5: plane-infrastructure: secret, values and webhook Ingress

Repository `~/github/Infrastructure/plane-infrastructure`, branch from `origin/main`. Chart files through Bash only (Global Constraints).

**Files:**

- Modify: `secrets.tf` (a second `aws_secretsmanager_secret` named `"${var.project}/github"`, `recovery_window_in_days = 7`, and no secret version: the value is written by hand, see Task 7), `charts/plane/values.yaml`, `charts/plane/tests/check.sh`, `README.md`
- Create: `charts/plane/templates/ingress-github-webhook.yaml`

**Interfaces:**

- Produces: secret keys `github_app_id`, `github_app_private_key` (base64 of the PEM, one line), `github_webhook_secret`; the Ingress `plane-github-webhook`; host value `githubWebhookHost: plane-github.majelanx.com`.

- [ ] **Step 1: IAM.** Two roles touch the new secret: plane-infrastructure's Terraform apply role creates it, the role behind the `infra-external-secrets` ClusterSecretStore reads it. Both covered it on 2026-12-07: the apply role gets Secrets Manager rights on `secret:${PROJECT_NAME}*` from security-iam-management's `configs/templates/build/default.yaml` (so the name keeps the `${var.project}/` prefix), and the store's role reads `secret:*` in its account (terraform-module-eks `data.tf`, policy `external_secrets`, at the `ref` majelan-clusters-eks pins). Check again with `git grep -n secretsmanager origin/main` in security-iam-management and `git grep -n secretsmanager <pinned tag>` in terraform-module-eks; if either no longer covers `<project>/github`, its PR goes into Task 7 before the plane-infrastructure merge.
- [ ] **Step 2:** `values.yaml`: append the new secret to `secretsManager`; in `externalSecrets.plane-app-env` add `MX_GITHUB_APP_ID`, `MX_GITHUB_APP_PRIVATE_KEY`, `MX_GITHUB_WEBHOOK_SECRET` from the three keys (same templating as the existing entries), and `MX_GITHUB_ORG`, `MX_GITHUB_WORKSPACE_SLUG`, `MX_GITHUB_LINK_ONLY_REPOSITORIES` as literals (private repository: the real values go there, never in the fork). Bump `plane-ce.planeVersion` to the fork tag of Task 7 (`v1.5.1-mx.4` unless another tag came first). `ALLOWED_HOSTS` is not set anywhere (Django default `*`, `common.py:95`): nothing to add.
- [ ] **Step 3:** The Ingress: one rule, host `githubWebhookHost`, one path `/api/majelan/github/webhook/`, `pathType: Exact`, backend `{{ .Release.Name }}-api` port 8000. Annotations: `group.name: internet-facing`, `scheme: internet-facing`, `listen-ports: '[{"HTTPS":443}]'`, `target-type: ip`, `backend-protocol: HTTP`, `healthcheck-path: /`, `success-codes: 200-499`, `external-dns.alpha.kubernetes.io/hostname`, and every load-balancer-level annotation the live members of the group set: `run-on auto kubectl --context <shared-services context> get ingress -A -o json`, keep those with `group.name == internet-facing`. Today they all set `ssl-policy: ELBSecurityPolicy-TLS-1-2-2017-01` and `load-balancer-attributes: routing.http2.enabled=true`, as Plane's main Ingress does. A conflicting load-balancer-level value fails the whole group's reconcile, so copy them exactly. `listen-ports` is per Ingress and stays HTTPS 443 only even though other members also listen on 80. Add no `inbound-cidrs` (the signature check is the protection; the spec's GitHub `hooks` source-IP condition stays out).
- [ ] **Step 4:** `check.sh`: scope the existing Ingress assertions to `.metadata.name=="plane"`, then add: the webhook Ingress has one rule, one path, `Exact`, `/api/majelan/github/webhook/` → `plane-api` 8000; its group and scheme are `internet-facing`; its listen ports are HTTPS 443 only; its host is `plane-github.majelanx.com`; the `plane` Ingress is still `internal`; the worker and beat Deployments (names from the rendered chart, `plane-beat-worker-wl` for beat) load `plane-app-env`; the rendered `WEB_URL` is `https://plane.majelanx.com`; `plane-app-env` has the six `MX_GITHUB_*` keys.
- [ ] **Step 5:** Run the chart checks (Running checks) and `terraform fmt -check -diff`. Expected: `chart checks passed`, no format diff.
- [ ] **Step 6:** README: in Secrets, the new secret, its three keys, how its value is written (Task 7 command) and that nobody writes into `<project>/app` (write-only in Terraform: a `put-secret-value` there replaces `SECRET_KEY`); in the ingress part, the public webhook host and path. `git diff | grep -n '{ {\|} }'` prints nothing.
- [ ] **Step 7:** Commit `feat(chart): receive GitHub webhooks`, push, open the PR. The `pr-infrastructure` plan must read 1 to add, 0 to change, 0 to destroy. Do not merge (Task 7).

### Task 6: majelan-clusters-eks: certificate for the webhook host

Repository `~/github/Infrastructure/majelan-clusters-eks`, branch from `origin/main`.

- [ ] **Step 1:** `envs/etx-majelan-shared-services.tfvars`: add `"plane-github.majelanx.com"` after `"plane.majelanx.com"` in the certificate alias list (one certificate per alias, DNS validation through Cloudflare, existing certificates are not replaced).
- [ ] **Step 2:** `terraform fmt -check -diff`; open the PR `feat(projects): add the Plane GitHub webhook certificate`. The PR plan must only add the new certificate and its validation records. Do not merge (Task 7).

### Task 7: Go-live (with the user, in this order)

Each step waits for the previous one. Stop and ask at every line marked **user**. Steps 6 to 8 need the database, so they run on a weekday between 06:30 and 20:00 Paris time.

- [ ] **Step 1 (user):** an org owner creates the GitHub App: webhook URL `https://plane-github.majelanx.com/api/majelan/github/webhook/`, webhook **inactive** for now, a generated webhook secret; repository permissions Contents read and write, Pull requests read and write, Checks read, Deployments read, Metadata read; events Create, Delete, Push, Pull request, Pull request review, Check suite, Deployment status; installed on all repositories of the org. If the form does not let you tick events while the webhook is inactive, tick them at Step 8. Keep the App id, the private key and the webhook secret.
- [ ] **Step 2:** Backend and web merged into the fork's `main`; tag `v1.5.1-mx.4` on `main`, wait for `fork-images.yml`, check the images exist in ECR. This comes before Step 3: the plane-infrastructure PR bumps `planeVersion`, and once merged a sync started by anyone else would pull a tag with no image.
- [ ] **Step 3:** Merge the plane-infrastructure PR (Task 5): its apply creates the empty secret. ArgoCD does not sync on its own, and nobody syncs `plane-app` before Step 6 (the secret stays empty until Step 4 and the migration waits for its go-ahead).
- [ ] **Step 4 (user):** write the secret in one call, from a file that never enters a repository: `aws secretsmanager put-secret-value --profile shared-services --secret-id <project>/github --secret-string file://<file>` with `{"github_app_id": "...", "github_app_private_key": "<output of openssl base64 -A -in <key.pem>>", "github_webhook_secret": "..."}`; then delete the file.
- [ ] **Step 5:** Merge the clusters-eks PR, publish its release (next tag after the latest `v6.*`: the apply runs on a published release, not on merge), wait for the workflow, then `aws acm list-certificates --profile shared-services` shows the new host `ISSUED`.
- [ ] **Step 6 (user):** go-ahead for the `majelan/0002_github` migration. Then delete the previous migration Job (`kubectl -n plane delete job plane-api-migrate-1`, as the README's Upgrades part says), sync `plane-app` in ArgoCD, and check: the migration Job succeeded, every pod ready, `kubectl get externalsecret -n plane` all `Ready=True`, `MX_GITHUB_APP_ID` present in the API pod's env (name only, never print values).
- [ ] **Step 7:** `kubectl describe ingress plane-github-webhook -n plane` and the same on another member of the `internet-facing` group: no `FailedBuildModel` or `FailedDeployModel` event. `dig @1.1.1.1 plane-github.majelanx.com` answers. `curl -s -o /dev/null -w '%{http_code}' -X POST https://plane-github.majelanx.com/api/majelan/github/webhook/` answers 401 (no signature), and `https://plane-github.majelanx.com/api/instances/` does not answer with Plane's JSON (it gets the listener's default action).
- [ ] **Step 8 (user):** activate the App's webhook (and tick the events if Step 1 could not). Then a push to a branch carrying a real key: the delivery shows 202 in the App's "Recent deliveries", its `GithubDelivery` row has `processed_at` set (Django shell in the API pod), the panel shows the branch, the work item moved to its `opened` state.
- [ ] **Step 9:** fork `docs/fork/plan.md`: GitHub integration live. plane-infrastructure README: anything Task 7 showed to be wrong.
