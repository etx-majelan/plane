# GitHub integration: backend implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Receive the webhooks of a GitHub App, link branches, pull requests, commits and deployments to work items by key, move work items forward, comment on pull requests, and serve the data and the branch creation to the web app.

**Architecture:** A `plane.majelan.github` package inside the fork's Django app: its own models (one migration), a webhook view that stores deliveries and hands their ids to Celery, one handler per GitHub event, a state automation module that writes through the normal activity path, and session-auth endpoints for the web. Upstream files get two patches (the beat schedule and its test).

**Tech Stack:** Django 5.2 + DRF, PostgreSQL, Celery on SQS, `requests` 2.33.0, `PyJWT` 2.15.1 and `cryptography` 50.0.0 (all already in `apps/api/pyproject.toml`, no new dependency), pytest + pytest-django + pytest-mock + factory-boy.

**Spec:** `docs/superpowers/specs/2026-12-07-github-integration-design.md`.

**Branch:** `feat/github-integration-backend`, from `origin/main` (with this plan and the spec merged first), opened as a draft PR. One migration, `majelan/0002_github`, applied only after the user's go-ahead.

**Out of this plan:** the web panel, dialog and settings tab, the infrastructure and the GitHub App itself (plan `2026-12-07-github-integration-web-go-live.md`).

**Deviation from the spec:** the bot user is created on first use (`get_or_create`) instead of by a data migration. Tests run with `--nomigrations`, so a data migration would never run in them, and this leaves one migration to apply instead of two.

## Global Constraints

- New files start with:
  ```
  # Copyright (c) 2026-present majelanX and contributors
  # SPDX-License-Identifier: AGPL-3.0-only
  # See the LICENSE file for details.
  ```
- Never add a file to `plane/db/migrations`. The only migration is `plane/majelan/migrations/0002_github.py`, generated with `makemigrations majelan` (it updates the `majelan:` line of `apps/api/migrations_lockfile.txt`, keep it). Never apply it to a real database.
- Every upstream file touched is listed in `docs/fork/README.md`, list "Patches to upstream files", in the same commit.
- Settings come from the environment, read on each call by `plane.majelan.github.config.get_config()`: `MX_GITHUB_APP_ID`, `MX_GITHUB_APP_PRIVATE_KEY` (base64 of the PEM), `MX_GITHUB_WEBHOOK_SECRET`, `MX_GITHUB_ORG`, `MX_GITHUB_WORKSPACE_SLUG`, `MX_GITHUB_LINK_ONLY_REPOSITORIES`, `MX_GITHUB_PRODUCTION_ENV_REGEX`, `MX_GITHUB_STAGING_ENV_REGEX`. Never read `GITHUB_CLIENT_ID` or `GITHUB_CLIENT_SECRET` (upstream login).
- With `MX_GITHUB_APP_ID` unset the module is off: the webhook answers 404, the development GET answers `{"configured": false}` with empty lists, every other endpoint answers 404, tasks return without doing anything.
- Endpoints that take a workspace slug answer 404 when it differs from `MX_GITHUB_WORKSPACE_SLUG`.
- GitHub calls go through `plane.majelan.github.client` only: base `https://api.github.com`, headers `Accept: application/vnd.github+json` and `X-GitHub-Api-Version: 2022-11-28`, `timeout=10`. Other modules call `client.gh(...)` and `client.paginate(...)` through the module attribute, so tests patch `plane.majelan.github.client.gh` and `plane.majelan.github.client.paginate` once.
- Celery tasks take ids, never payloads, and are idempotent (SQS delivers at least once).
- A daily crontab entry runs between 11:00 and 16:59 UTC (`test_beat_schedule.py` enforces it).
- A state change made by the integration never moves a work item to an earlier state and never touches a work item in the `cancelled` group.
- No data-specific value (project keys, repository names, logins, hosts) in code, tests or docs: tests use the project identifiers of the existing fixtures (`MJP`, `OTH`, `FRN`) and repositories under `example-org`.
- Commit messages: Conventional Commits with the scopes in `git log` (`feat(api)`, `fix(api)`, `docs(fork)`, `chore`), English, ending with the `Co-Authored-By` trailer. Commit through `run-on auto git commit -F <file in .git/>` (the husky hook needs pnpm).

### Running tests

From the container: `run-on auto 'cd /Users/abusutil/github/Majelan-Apps/plane && docker compose -f docker-compose-test.yml run --rm api-tests pytest <args>'`, then `docker compose -f docker-compose-test.yml down -v`. Docker on the Mac needs the workarounds in `~/github/CLAUDE.md`, section "Docker on the Mac through run-on": build `plane-api-tests` from a copy of `apps/api/Dockerfile.dev` where the ghcr `uv` image is replaced by `astral/uv:0.12.21`, with a temporary `DOCKER_CONFIG`. Paths below are relative to `apps/api`.

### Shared test fixtures

`plane/tests/unit/majelan/github/conftest.py` (Task 1, extended by later tasks) re-exports `project`, `states`, `other_project`, `foreign_project`, `celery_eager` from `plane.tests.contract.api.majelan.conftest` (as `plane/tests/contract/app/majelan/conftest.py` does), and adds:

- `github_env` (autouse): sets every `MX_GITHUB_*` variable with `monkeypatch.setenv` (a 2048-bit RSA key generated once per session with `cryptography`, org `example-org`, workspace slug `test-workspace`, webhook secret `s3cret`), and replaces `settings.CACHES` with a `LocMemCache`, then `cache.clear()`.
- `gh` and `paginate`: `mocker.patch("plane.majelan.github.client.gh")` and `mocker.patch("plane.majelan.github.client.paginate")`.
- `plane/tests/unit/majelan/github/payloads.py`: builders returning GitHub-shaped dicts, `repo(name="app", private=True, default_branch="main", id=1)`, `pull_request(number=1, title="", body="", head_ref="feature", state="open", draft=False, merged=False, merge_commit_sha=None, updated_at="2026-12-07T10:00:00Z", fork=False, commits=1, requested_reviewers=())`, `push(ref, commits)`, `deployment_status(state, environment, ref, sha, deployment_id=1)`.

## Review Focus

1. A burst of more than 30 deliveries a minute from GitHub must all be accepted: the default `AnonRateThrottle` (`30/minute`, `REST_FRAMEWORK` in `plane/settings/common.py`) must not apply to the webhook. Test in Task 3.
2. A delivery that failed for a reason other than the database being down (bad signature 401, a body over Django's `DATA_UPLOAD_MAX_MEMORY_SIZE` of 5 MiB, refused with 400 when `request.body` is read, a bug 500 repeated) must not be redelivered every 15 minutes for 3 days. Test in Task 8.
3. Editing a wrong key out of a pull request title must drop that link and its bot comment line, and must not move any work item back. Test in Task 6.
4. A redelivered older snapshot (an `opened` delivery processed after `closed`) must not reopen the stored pull request. Test in Task 6.
5. Text shaped like a key that is not one (`UTF-8`, `SHA-256`, a key of a project in another workspace, a 13-letter identifier) must link nothing. Test in Task 4.

---

### Task 1: Configuration and models

**Files:**

- Create: `plane/majelan/github/__init__.py`, `plane/majelan/github/config.py`, `plane/majelan/github/models.py`, `plane/majelan/migrations/0002_github.py` (generated)
- Modify: `plane/majelan/models.py` (import the github models at the end so Django registers them), `migrations_lockfile.txt` (generated)
- Test: `plane/tests/unit/majelan/github/__init__.py`, `plane/tests/unit/majelan/github/conftest.py`, `plane/tests/unit/majelan/github/payloads.py`, `plane/tests/unit/majelan/github/test_config.py`, `plane/tests/unit/majelan/github/test_models.py`

**Interfaces:**

- Produces: `GithubConfig` (frozen dataclass: `app_id: str`, `private_key: str` (PEM text), `webhook_secret: bytes`, `org: str`, `workspace_slug: str`, `link_only_repositories: frozenset[str]` (lower-cased full names), `production_env: re.Pattern`, `staging_env: re.Pattern`); `get_config() -> GithubConfig | None`; `stage_for_environment(config, environment: str) -> str | None` (`"production"`, `"staging"` or `None`; production tested first).
- Produces, all `BaseModel` subclasses, `db_table` prefixed `majelan_github_`, links and deliveries always hard-deleted (`all_objects` queryset delete):
  - `GithubDelivery`: `guid` CharField(64, unique), `event` CharField(64), `action` CharField(64, default ""), `payload` JSONField, `processed_at` DateTimeField(null), `error` TextField(default ""). `created_at` is the reception time.
  - `GitRepository`: `github_id` BigIntegerField(unique), `full_name` CharField(255), `default_branch` CharField(255), `html_url` CharField(500), `archived` and `private` BooleanField, `last_production_deployed_at` DateTimeField(null), `deployments_seeded` BooleanField(default False).
  - `GitBranch`: `repository` FK (CASCADE, `related_name="branches"`), `name` CharField(255), `html_url` CharField(500), `ref_deleted_at` DateTimeField(null) (named so because `deleted_at` is the soft-delete field); unique (`repository`, `name`).
  - `GitPullRequest`: `repository` FK (`related_name="pull_requests"`), `number` IntegerField, `title` CharField(512), `html_url`, `state` CharField(16, choices `draft`/`open`/`merged`/`closed`), `author_login` CharField(255), `head_ref` CharField(255), `head_sha` CharField(40), `merge_commit_sha` CharField(40, null), `merged_at` DateTimeField(null), `requested_reviewers` JSONField(default=list), `reviews` JSONField(default=dict, login → latest state), `checks_conclusion` CharField(16, null, choices `success`/`failure`/`pending`), `commits_count` IntegerField(default 0), `github_updated_at` DateTimeField, `bot_comment_id` BigIntegerField(null); unique (`repository`, `number`).
  - `GitCommit`: `repository` FK, `sha` CharField(40), `message` CharField(1024) (first line), `author_login` CharField(255, default ""), `html_url`, `committed_at` DateTimeField(null); unique (`repository`, `sha`).
  - `GitWorkItemLink`: `issue` FK `db.Issue` (CASCADE, `related_name="majelan_git_links"`), nullable FKs `branch`, `pull_request`, `commit` (CASCADE), `automation` BooleanField; check constraint "exactly one of the three is set"; three unique constraints (`issue`, target) each conditioned on that target being not null.
  - `GitDeployment`: `repository` FK, `github_id` BigIntegerField(unique), `environment` CharField(255), `stage` CharField(16, `staging`/`production`), `sha` CharField(40), `ref` CharField(255), `html_url` CharField(500), `deployed_at` DateTimeField.
  - `GitWorkItemStage`: `issue` FK `db.Issue` (`related_name="majelan_git_stages"`), `stage`, `deployment` FK, `reached_at`; unique (`issue`, `stage`).
  - `GitProjectSettings`: `project` OneToOneField `db.Project` (`related_name="majelan_github_settings"`), `repositories` ManyToManyField(`GitRepository`, blank), `state_mapping` JSONField(default=dict).

- [ ] **Step 1: Write the failing tests**

`test_config.py`: `test_off_without_app_id` (`monkeypatch.delenv("MX_GITHUB_APP_ID")` → `None`); `test_reads_settings` (private key decoded from base64, `webhook_secret == b"s3cret"`); `test_link_only_list` (`" Example-Org/Memory , ,example-org/x"` → `frozenset({"example-org/memory", "example-org/x"})`); `test_default_stages` parametrized: `production`, `prod`, `app-prod`, `PRODUCTION`, `web_production` → `"production"`; `staging`, `app-staging` → `"staging"`; `preprod`, `production-eu`, `ci`, `stagingx` → `None`; `test_stage_regex_override` (`MX_GITHUB_STAGING_ENV_REGEX="^qa$"` → `qa` is staging, `staging` is `None`).

`test_models.py` (`django_db`): `test_link_needs_exactly_one_target` (none set and two set → `IntegrityError`); `test_link_unique_per_target`; `test_stage_unique_per_issue_and_stage`.

- [ ] **Step 2: Run, expect `ModuleNotFoundError`.** `pytest plane/tests/unit/majelan/github -v`
- [ ] **Step 3: Implement** `config.py` and `models.py` as in Interfaces (regex defaults `(^|[-_])(production|prod)$` and `(^|[-_])staging$`, both `re.IGNORECASE`), then `docker compose -f docker-compose-test.yml run --rm api-tests python manage.py makemigrations majelan --name github`. Check that `0002_github.py` depends on `("majelan", "0001_initial")` and that `migrations_lockfile.txt` now reads `majelan: 0002_github`.
- [ ] **Step 4: Run, expect PASS;** `python manage.py makemigrations --check --dry-run` prints "No changes detected".
- [ ] **Step 5: Commit** `feat(api): add the GitHub integration settings and models`.

### Task 2: GitHub API client

**Files:**

- Create: `plane/majelan/github/client.py`
- Test: `plane/tests/unit/majelan/github/test_client.py`

**Interfaces:**

- Produces: `class GithubError(Exception)` with `status: int` and `body: dict | str`; `app_jwt(config, now: int | None = None) -> str` (RS256, `iat = now - 60`, `exp = now + 540`, `iss = app_id`); `installation_token(config) -> str`; `gh(method: str, path: str, *, config, app: bool = False, params: dict | None = None, json: dict | None = None) -> requests.Response` (raises `GithubError` on status ≥ 400; `app=True` authenticates with the JWT, otherwise with the installation token); `paginate(path: str, *, config, app: bool = False, params: dict | None = None, item_key: str | None = None) -> Iterator[dict]` (follows `Link: rel="next"`, `per_page=100`; `item_key` names the list inside an object response, e.g. `"repositories"`).
- Cache keys: `majelan:github:installation_id` (no expiry, from `GET /orgs/{org}/installation` with the JWT), `majelan:github:installation_token` (token and `expires_at` from `POST /app/installations/{id}/access_tokens`, reused until 5 minutes before `expires_at`).

- [ ] **Step 1: Write the failing tests** (patch `plane.majelan.github.client.requests.request`): `test_app_jwt_claims` (decoded with the public key: `iss`, `exp - iat == 600`); `test_installation_token_cached` (two `gh` calls → one `access_tokens` POST, one `installation` GET); `test_installation_token_refreshed_near_expiry` (`expires_at` 4 minutes ahead → new POST); `test_paginate_follows_link_header` (two pages → all items, second URL taken from `Link`); `test_paginate_item_key`; `test_error_raises_github_error` (422 → `GithubError.status == 422`, `body` is the JSON).
- [ ] **Step 2: Run, expect failures.** `pytest plane/tests/unit/majelan/github/test_client.py -v`
- [ ] **Step 3: Implement** with `requests.request` and `jwt.encode(..., algorithm="RS256")`.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(api): add the GitHub App client`.

### Task 3: Webhook endpoint and delivery processing

**Files:**

- Create: `plane/majelan/github/webhook.py`, `plane/majelan/github/tasks.py`, `plane/majelan/github/handlers.py` (holds `HANDLERS = {}` until Task 6), `plane/majelan/tasks.py` (imports `plane.majelan.github.tasks` so `app.autodiscover_tasks()` registers it)
- Modify: `plane/majelan/app/urls.py` (route `majelan/github/webhook/`, served at `/api/majelan/github/webhook/`)
- Test: `plane/tests/unit/majelan/github/test_webhook.py`

**Interfaces:**

- Consumes: `get_config` (Task 1).
- Produces: `EVENTS = frozenset({"pull_request", "pull_request_review", "create", "delete", "push", "check_suite", "deployment_status"})`; `verify_signature(secret: bytes, body: bytes, header: str | None) -> bool` (`hmac.compare_digest` against `"sha256=" + hexdigest`); `GithubWebhookEndpoint` (DRF `APIView`, `authentication_classes = []`, `permission_classes = [AllowAny]`, `throttle_classes = []`); task `process_github_delivery(delivery_id: str)` (skips a row with `processed_at` set, calls `HANDLERS[event](config, payload)`, sets `processed_at`, or stores `error` (the exception's repr) and logs it without re-raising); `HANDLERS: dict[str, Callable[[GithubConfig, dict], None]]`.

The view, in this order: 404 when off; read `request.body`; 401 when the signature is missing or wrong; 202 for an event outside `EVENTS` (that includes `ping`); `GithubDelivery.objects.get_or_create(guid=X-GitHub-Delivery, defaults=...)`, 503 on `OperationalError` or `InterfaceError`; on creation `process_github_delivery.delay(str(id))` through `transaction.on_commit`; 202.

- [ ] **Step 1: Write the failing tests** (`client.post("/api/majelan/github/webhook/", data=body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=..., HTTP_X_GITHUB_EVENT=..., HTTP_X_GITHUB_DELIVERY=...)`, task `.delay` patched):
  - `test_off_is_404`; `test_missing_or_bad_signature_is_401` (no row written: `django_assert_num_queries(0)` around the bad-signature request);
  - `test_unsubscribed_event_is_202_and_stored_nowhere` (`ping`);
  - `test_valid_delivery_stored_and_enqueued` (202, one row with event, action, payload; `.delay` called once with its id);
  - `test_redelivery_same_guid_not_enqueued_twice`;
  - `test_database_down_is_503` (patch `GithubDelivery.objects.get_or_create` to raise `OperationalError`);
  - `test_not_throttled` (40 valid deliveries in a row → all 202);
  - `test_process_marks_processed` and `test_process_stores_error` (a handler raising `ValueError("x")` → `error` contains `x`, `processed_at` stays null, no exception escapes), `test_process_skips_processed_row`.
- [ ] **Step 2: Run, expect 404s and import errors.** `pytest plane/tests/unit/majelan/github/test_webhook.py -v`
- [ ] **Step 3: Implement.** The body is parsed with `json.loads(request.body)`, never `request.data` (the signature covers the raw bytes).
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(api): receive GitHub App webhooks`.

### Task 4: Key detection

**Files:**

- Create: `plane/majelan/github/keys.py`
- Test: `plane/tests/unit/majelan/github/test_keys.py`

**Interfaces:**

- Produces: `KEY_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9]{0,11})-(\d+)\b")`; `find_keys(*texts: str | None) -> list[str]` (upper-cased `IDENT-N`, first-seen order, no duplicates); `resolve_keys(workspace_slug: str, keys: Iterable[str]) -> dict[str, Issue]` (project `identifier` + `sequence_id` in that workspace, `Issue.objects`, so soft-deleted items are out; a key whose identifier is not a project of the workspace is looked up by exact `external_id` among the workspace's issues with `external_source="jira"`, and skipped when more than one matches).

- [ ] **Step 1: Write the failing tests**: `test_find_keys` (`("feat/mjp-12-x", "Fix MJP-3, MJP-12 and UTF-8", None)` → `["MJP-12", "MJP-3", "UTF-8"]`); `test_thirteen_letter_identifier_ignored` (`"ABCDEFGHIJKLM-1"` → `[]`); `test_resolve_existing_key`; `test_resolve_ignores_unknown_and_lookalikes` (`UTF-8`, `SHA-256`, `MJP-999` → absent); `test_resolve_ignores_other_workspace` (an issue of `foreign_project` keyed `FRN-1` → absent); `test_resolve_jira_fallback` (issue with `external_source="jira"`, `external_id="OLD-7"` → `resolve_keys(slug, ["OLD-7"])["OLD-7"]` is it); `test_fallback_not_used_for_project_identifiers` (an issue with `external_id="MJP-5"` while `MJP-5` does not exist → absent); `test_fallback_ambiguous_skipped`.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement** with two queries at most (projects by identifier, then issues).
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(api): detect work item keys in GitHub text`.

### Task 5: State automation

**Files:**

- Create: `plane/majelan/github/automation.py`
- Modify: `plane/majelan/api/epics.py` (split `track` so the body is reusable without a request)
- Test: `plane/tests/unit/majelan/github/test_automation.py`

**Interfaces:**

- Produces in `plane/majelan/api/epics.py`: `track_as(actor_id: str, origin: str, slug: str, project_id, issue_id, data: dict, current_instance: str | None) -> None` (the current body of `track`); `track(request, ...)` keeps its signature and calls `track_as(str(request.user.id), base_host(request=request, is_app=True), ...)`.
- Produces in `automation.py`: `EVENTS = ("opened", "review_requested", "approved", "merged", "staging", "production")`; `bot_user() -> User` (`get_or_create` on `username="majelan-github"`, defaults `email="github@majelan.invalid"`, `display_name="GitHub"`, `first_name="GitHub"`, `is_bot=True`, `bot_type="MAJELAN_GITHUB"`, unusable password; on `IntegrityError` fetch again); `default_mapping(project) -> dict[str, str | None]` (`opened` → id of the `started` state with the lowest `sequence`, `production` → same in `completed`, the other four → `None`); `effective_mapping(project) -> dict[str, str | None]` (defaults overridden by the keys present in `GitProjectSettings.state_mapping`); `target_state(project, event) -> State | None` (a mapped id that is not a live state of the project gives `None`); `is_forward(current: State, target: State) -> bool` (rank `triage` 0, `backlog` 1, `unstarted` 2, `started` 3, `completed` 4, then `sequence`; `False` when either is `cancelled`); `advance(issue_ids: Iterable, event: str) -> list` (ids moved).

`advance` saves `issue.state` with `issue.save()` (upstream `_sync_completed_at` sets `completed_at`), then calls `track_as(str(bot_user().id), settings.WEB_URL, slug, project_id, issue.id, {"state_id": str(new.id)}, json.dumps({"state_id": str(old.id)}))`.

- [ ] **Step 1: Write the failing tests** (`django_db`, `celery_eager` where history is checked):
  - `test_default_mapping` (`opened` → `states["started"]`, `production` → `states["completed"]`, `merged` → `None`);
  - `test_mapping_override` (`state_mapping={"merged": completed_id, "opened": None}`);
  - `test_never_backwards` (item in `completed`, `advance(..., "opened")` → `[]`, state unchanged);
  - `test_cancelled_untouched`;
  - `test_same_group_compares_sequence` (two `started` states, sequences 1000 and 2000, item on 2000, `opened` mapped to 1000 → unchanged);
  - `test_triage_is_earliest`;
  - `test_transition_written_as_bot` (an `IssueActivity` with `field="state"` and `actor` the bot; `completed_at` set after `production`);
  - `test_mapped_state_of_other_project_ignored`.
- [ ] **Step 2: Run, expect failures.** `pytest plane/tests/unit/majelan/github/test_automation.py -v`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS,** then the epic suites that use `track`: `pytest plane/tests/contract/app/majelan plane/tests/contract/api/majelan -q`.
- [ ] **Step 5: Commit** `feat(api): move work items forward from GitHub events`.

### Task 6: Event handlers and links

**Files:**

- Modify: `plane/majelan/github/handlers.py`
- Test: `plane/tests/unit/majelan/github/test_handlers.py`

**Interfaces:**

- Consumes: `find_keys`, `resolve_keys` (Task 4), `advance` (Task 5), `client.gh` (Task 2).
- Produces: `upsert_repository(payload_repo: dict) -> tuple[GitRepository, bool]` (updates `full_name`, `default_branch`, `html_url`, `archived`, `private`; `bool` is "created"); `link(issue_ids, *, automation: bool, branch=None, pull_request=None, commit=None)`; `sync_pull_request(config, payload) -> GitPullRequest | None` (`None` for a fork); `has_recent_production(repo) -> bool` (`last_production_deployed_at` within 90 days); `HANDLERS` filled for `pull_request`, `pull_request_review`, `create`, `delete`, `push`, `check_suite`.

Rules the tests pin:

- A pull request is from a fork when `head.repo` is null or its `id` differs from `base.repo.id`: nothing is stored or linked.
- A stored snapshot is replaced only when the payload's `updated_at` is not older than `github_updated_at` (row locked with `select_for_update` inside `transaction.atomic`).
- When a snapshot changes `head_sha`, `checks_conclusion` goes back to null (the old commit's CI result must not show for the new head).
- State: `merged` when `merged` is true, `closed` when closed, `draft` when `draft`, else `open`.
- Links are recomputed on every `pull_request` and `pull_request_review` event: automation for keys of `head.ref` and `title`, link-only for keys of `body`; links of keys no longer present are hard-deleted. In a repository of `link_only_repositories` every link is link-only.
- Transitions, on automation links of the pull request plus the automation links of the stored branch named `head_ref`: `opened`/`reopened` → `opened`; `review_requested` or `ready_for_review` → `review_requested`; `closed` with `merged` → `merged`, then `production` too when `has_recent_production(repo)` is false.
- Reviews: `reviews[login] = state` for `APPROVED`, `CHANGES_REQUESTED`, `DISMISSED`; `COMMENTED` leaves the map alone; `approved` fires when the map is not empty and every value is `APPROVED`.
- `create` (`ref_type == "branch"`): store the branch, automation links for the keys of its name, `opened`. `delete`: set `ref_deleted_at`. `push` to `refs/heads/*`: store the branch if its name has a key and it is unknown, and store each commit of `commits` whose message has a key, with link-only links.
- `check_suite` (`requested`, `rerequested`, `completed`): for each stored pull request of the repository whose `head_sha` is the suite's `head_sha`, `checks_conclusion` from `GET /repos/{full_name}/commits/{sha}/check-suites`: `failure` if any completed suite concluded `failure`, `timed_out`, `cancelled` or `action_required`; `pending` if any suite is not completed; `success` otherwise.

- [ ] **Step 1: Write the failing tests** (`django_db`; `advance` patched with `mocker.spy` where only the calls matter):
  - `test_pr_opened_links_and_starts` (title `"MJP-1 Add x"`, body `"see MJP-2"` → MJP-1 automation, MJP-2 link-only; MJP-1 moves to started, MJP-2 does not);
  - `test_pr_from_fork_ignored` (title `"MJP-1"`, `fork=True` → no `GitPullRequest`, no link, no transition);
  - `test_pr_edit_drops_removed_key` (title `"MJP-1"` then edited to `"MJP-3"` → MJP-1 link gone, MJP-1 state unchanged, MJP-3 linked);
  - `test_older_snapshot_ignored` (`closed` processed, then `opened` with an earlier `updated_at` → state stays `closed`);
  - `test_merge_without_recent_production_completes` (merged, repository never deployed → `advance` called with `merged` then `production`);
  - `test_merge_with_recent_production_only_merged` (`last_production_deployed_at` 10 days ago);
  - `test_link_only_repository` (`MX_GITHUB_LINK_ONLY_REPOSITORIES="example-org/app"` → links with `automation=False`, `advance` never called);
  - `test_review_approved` (two reviewers approve → `approved`; one `COMMENTED` after an approval keeps it approved; one `CHANGES_REQUESTED` → no `approved`);
  - `test_branch_create_and_delete`; `test_push_stores_keyed_commits_only`;
  - `test_new_head_resets_checks` (`checks_conclusion="success"`, then a `synchronize` with another head sha → null);
  - `test_check_suite_aggregates` (suites `success` + in progress → `pending`; `success` + `failure` → `failure`).
- [ ] **Step 2: Run, expect failures.** `pytest plane/tests/unit/majelan/github/test_handlers.py -v`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(api): link branches, pull requests and commits to work items`.

### Task 7: Bot comment on pull requests

**Files:**

- Create: `plane/majelan/github/comment.py`
- Modify: `plane/majelan/github/tasks.py` (task `sync_bot_comment`), `plane/majelan/github/handlers.py` (after a change of a pull request's links or title, `transaction.on_commit` → `sync_bot_comment.delay(str(pr.id))`)
- Test: `plane/tests/unit/majelan/github/test_comment.py`

**Interfaces:**

- Produces: `comment_body(pr: GitPullRequest) -> str | None` (`None` when the pull request has no link and no comment yet); task `sync_bot_comment(pull_request_id: str)`.

Body, automation links first, then by key:

```
<!-- majelan-plane-links -->
Linked work items in Plane:
- [MJP-1 Add x](<WEB_URL>/test-workspace/browse/MJP-1/)
```

With no link left the body is `<!-- majelan-plane-links -->\nNo linked work items in Plane.` (the comment is edited, never deleted). `[` and `]` in titles are escaped with a backslash.

- [ ] **Step 1: Write the failing tests**: `test_creates_then_edits` (first sync → `POST /repos/example-org/app/issues/1/comments`, `bot_comment_id` stored; second → `PATCH /repos/example-org/app/issues/comments/<id>`); `test_public_repository_never_commented`; `test_no_links_no_comment`; `test_links_removed_edits_to_empty_text`; `test_deleted_comment_recreated` (PATCH raises `GithubError(404)` → POST, new id stored); `test_body_order_and_escaping`.
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS,** plus `test_handlers.py`.
- [ ] **Step 5: Commit** `feat(api): comment linked work items on pull requests`.

### Task 8: Night replay and delivery purge

**Files:**

- Modify: `plane/majelan/github/tasks.py`, `plane/celery.py` (two `beat_schedule` entries), `plane/tests/unit/bg_tasks/test_beat_schedule.py` (`len(daily) == 11`), `docs/fork/README.md` (both upstream patches)
- Test: `plane/tests/unit/majelan/github/test_replay.py`, `plane/tests/unit/bg_tasks/test_beat_schedule.py`

**Interfaces:**

- Produces: tasks `replay_failed_deliveries()` and `purge_github_deliveries()` (hard-deletes deliveries older than 30 days); beat entries `"majelan-github-replay-failed-deliveries"` (`schedule(run_every=timedelta(minutes=15))`) and `"check-every-day-to-purge-github-deliveries"` (`crontab(hour=16, minute=0)`).

`replay_failed_deliveries` lists `client.paginate("/app/hook/deliveries", app=True)` (newest first) and stops at the first entry delivered before `max(now - 3 days, watermark - 1 hour)`, the watermark being the start time of the last completed run (cache key `majelan:github:replay_watermark`, no expiry; absent → 3 days). It groups entries by `guid` and, for each GUID with no `GithubDelivery` row, no entry with a 2xx `status_code`, fewer than 3 entries, and a latest entry whose `status_code` is 0 or ≥ 500, calls `POST /app/hook/deliveries/{latest id}/attempts` (app JWT). At most 500 redeliveries per run. The watermark is written at the end of a run.

- [ ] **Step 1: Write the failing tests**: `test_redelivers_503_without_row`; `test_skips_known_guid`; `test_skips_client_errors` (400, 401 → no POST); `test_stops_after_three_attempts` (three entries of one GUID, all 503 → no POST); `test_skips_guid_with_a_success`; `test_stops_at_watermark` (entries older than watermark − 1 h are not read: `paginate` is a generator and the test asserts the iteration stopped); `test_off_does_nothing`; `test_purge_keeps_recent`. In `test_beat_schedule.py`: `test_replay_is_an_interval_entry` (`type(entry["schedule"]) is schedule`, `run_every == timedelta(minutes=15)`) and the count 11.
- [ ] **Step 2: Run, expect failures.** `pytest plane/tests/unit/majelan/github/test_replay.py plane/tests/unit/bg_tasks/test_beat_schedule.py -v`
- [ ] **Step 3: Implement.** Then read `DatabaseScheduler.enabled_models_qs` in the installed django-celery-beat (2.9.0) and confirm that interval entries are loaded at any hour (the ±2 hour filter applies to crontab entries only). If it does not, stop and report.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(api): replay GitHub deliveries missed while the database was stopped`.

### Task 9: Deployments

**Files:**

- Create: `plane/majelan/github/deployments.py`
- Modify: `plane/majelan/github/handlers.py` (`deployment_status` in `HANDLERS`; `upsert_repository` enqueues the seed on creation), `plane/majelan/github/tasks.py` (task `seed_repository_deployments`)
- Test: `plane/tests/unit/majelan/github/test_deployments.py`

**Interfaces:**

- Consumes: `stage_for_environment` (Task 1), `find_keys`, `resolve_keys` (Task 4), `advance` (Task 5), the models' links (Task 6).
- Produces: `on_deployment_status(config, payload)`; `counts(config, repo, ref: str) -> bool` (`ref == repo.default_branch`, or `GET /repos/{full_name}/git/ref/tags/{ref}` answers 200); `shipped_commits(config, repo, base: str, head: str) -> list[dict] | None` (`GET /repos/{full_name}/compare/{base}...{head}` with pagination; `None` when `status` is `behind` or `identical`); task `seed_repository_deployments(repository_id: str)`.

`on_deployment_status`: only `deployment_status.state == "success"`, a stage from the environment, and `counts(...)`. Store a `GitDeployment` (unique `github_id`, a redelivery does nothing). A production deployment sets `repo.last_production_deployed_at`. The previous `GitDeployment` of the same repository and stage is the base; without one, the deployment is a baseline and marks nothing. For the shipped commits: every issue keyed in a commit message, and every issue linked either way to a stored pull request of the repository whose `merge_commit_sha` is in the range, gets a `GitWorkItemStage` (`get_or_create`, first time only); only the automation links of those pull requests and of their head branches get `advance(..., stage)`.

`seed_repository_deployments`: once per repository (`deployments_seeded`), reads `GET /repos/{full_name}/deployments` newest first until `created_at` is older than 90 days, and sets `last_production_deployed_at` to the first production deployment whose `ref` counts. It does not check the deployment's statuses (this only decides the 90-day rule).

- [ ] **Step 1: Write the failing tests**: `test_non_success_ignored`; `test_unknown_environment_ignored`; `test_branch_ref_ignored` (ref `feature/x`, tag lookup 404); `test_first_deployment_is_baseline`; `test_commit_key_gets_stage_without_transition`; `test_merged_pr_automation_link_moves_to_production` (automation-linked MJP-1 → completed state and stage row; link-only MJP-2 → stage row only); `test_rollback_marks_nothing` (compare `behind`); `test_stage_recorded_once`; `test_production_updates_repository`; `test_redelivery_ignored`; `test_seed_finds_recent_production` (10 days ago on `main` → set); `test_seed_ignores_old_and_non_counting` (100 days old, or ref `feature/x` → `None`, `deployments_seeded` true).
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS,** plus `test_handlers.py`.
- [ ] **Step 5: Commit** `feat(api): mark work items reached by GitHub deployments`.

### Task 10: Endpoints for the web

**Files:**

- Create: `plane/majelan/github/views.py`, `plane/majelan/github/branch_names.py`
- Modify: `plane/majelan/app/urls.py`
- Test: `plane/tests/unit/majelan/github/test_branch_names.py`, `plane/tests/contract/app/majelan/test_github_endpoints.py`

**Interfaces:**

- Consumes: `effective_mapping`, `EVENTS`, `advance` (Task 5), `link`, `upsert_repository` (Task 6), `client` (Task 2).
- Produces: `is_valid_branch_name(name: str) -> bool` (git `check-ref-format` rules for a branch: no space or control character, none of `~ ^ : ? * [ \`, no `..`, no `@{`, no `//`, does not start or end with `/` or `.`, no component ending in `.lock` or starting with `.`, at most 255 bytes); `branch_suffix(issue) -> str` (`<IDENT>-<N>-<slug>`: the title folded to ASCII with `unicodedata` NFKD, lower-cased, every run of characters outside `[a-z0-9]` turned into one `-`, trimmed of `-`, cut to 50 characters at the last `-` that fits; `<IDENT>-<N>` alone when the slug is empty); `installation_repositories(config) -> list[dict]` (`client.paginate("/installation/repositories", item_key="repositories")`, archived ones dropped, cached 5 minutes under `majelan:github:repositories`, items `{"id", "full_name", "default_branch", "private"}`).
- Produces, session auth (`plane.app.views.base.BaseAPIView`), paths relative to `/api/`:
  - `GET workspaces/<str:slug>/projects/<uuid:project_id>/issues/<uuid:issue_id>/development/` (admins and members):
    ```
    {"configured": true, "branch_suffix": str,
     "pull_requests": [{"id", "repository", "number", "title", "html_url", "state", "approved", "checks_conclusion",
                        "requested_reviewers", "reviews", "commits_count", "author_login", "head_ref", "merged_at", "automation"}],
     "branches": [{"id", "repository", "name", "html_url", "automation"}],
     "commits": [{"id", "repository", "sha", "message", "html_url", "author_login", "committed_at"}],
     "stages": [{"stage", "environment", "html_url", "reached_at"}]}
    ```
    `repository` is the full name. `approved` is true for an open pull request whose `reviews` are all `APPROVED`. `branches` leaves out deleted branches and those that are the `head_ref` of a stored pull request of the same repository.
  - `POST .../issues/<uuid:issue_id>/development/branches/` `{"repository_id": <GitHub id>, "name": str}` (admins and members): 400 when the name is invalid or the repository is not in `installation_repositories`; head of the default branch from `GET /repos/{full_name}/git/ref/heads/{default_branch}`, then `POST /repos/{full_name}/git/refs`; a `GithubError` 422 whose message says the reference exists → 409. On 201: the `GitBranch` stored, an automation link (link-only in a link-only repository), `advance([issue.id], "opened")`, body `{"name", "html_url"}`.
  - `GET workspaces/<str:slug>/github/repositories/` (workspace admins and members).
  - `GET` and `PATCH workspaces/<str:slug>/projects/<uuid:project_id>/github/` (GET admins and members, PATCH project admins): body and response `{"repository_ids": [GitHub ids], "state_mapping": {event: state id or null}}`; the response's `state_mapping` holds all six events with defaults applied. PATCH answers 400 for an unknown event, a state that is not a live state of the project, or a repository outside the installation; repositories are upserted as `GitRepository`.

- [ ] **Step 1: Write the failing tests**: `test_branch_names.py` with `branch_suffix` (title `"Améliorer l'export CSV (v2) : urgent"` → `"MJP-12-ameliorer-l-export-csv-v2-urgent"`; a 120-character title → slug of at most 50 characters not ending with `-`; title `"!!!"` → `"MJP-12"`), valid `feat/MJP-12-add-x` and invalid `a b`, `/x`, `x/`, `x..y`, `x.lock`, `x/.y`, `@{x`, `x~1`, `x^`, `x:y`, `x?`, `x*`, `x[`, `x\\y`, 256 bytes. `test_github_endpoints.py` (session clients; a member and a guest created inline as in `plane/tests/contract/api/majelan/conftest.py`, but with `force_authenticate`):
  - `test_development_lists_linked_objects` (one pull request with checks, its head branch hidden, a second branch shown, a commit, a stage);
  - `test_development_not_configured` (`{"configured": false, ...}` with empty lists);
  - `test_development_guest_forbidden` (403);
  - `test_create_branch` (201, branch and automation link stored, `advance` called with `opened`);
  - `test_create_branch_exists_is_409`; `test_create_branch_invalid_name_is_400`; `test_create_branch_unknown_repository_is_400`;
  - `test_repositories_cached` (two GETs → one `paginate` call);
  - `test_settings_defaults`; `test_settings_patch_member_forbidden`; `test_settings_patch_rejects_other_project_state`; `test_settings_patch_roundtrip`;
  - `test_wrong_workspace_is_404` (a workspace other than `MX_GITHUB_WORKSPACE_SLUG`).
- [ ] **Step 2: Run, expect failures.** `pytest plane/tests/unit/majelan/github/test_branch_names.py plane/tests/contract/app/majelan/test_github_endpoints.py -v`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(api): serve development data and branch creation to the web`.

### Task 11: Documentation and full suite

**Files:**

- Modify: `docs/fork/README.md` ("What the fork adds": a GitHub integration item linking to the spec, with the `MX_GITHUB_*` settings; replace "GitHub synchronisation and the Jira import are not part of this repository." by a sentence saying only the Jira import is not part of it; check the two Task 8 patch entries), `docs/fork/plan.md` (the "GitHub sync (PR/issue links), through API v1 and webhooks" line and the open "GitHub sync service" item now describe the in-fork GitHub App integration, backend done)

- [ ] **Step 1: Update the two files;** `grep -rn -i "github sync\|silo\|MX_GITHUB" docs/` and fix anything now false.
- [ ] **Step 2: Run the whole suite:** `pytest plane/tests -q`. Expected: no failure that `origin/main` does not have (compare with a run there if any).
- [ ] **Step 3: Commit** `docs(fork): document the GitHub integration backend`.
