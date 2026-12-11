# Slack Ticket Creation Implementation Plan

**Decision asked:** approve this plan and choose how it runs (subagent per task, or one session with a review at the end). After the design was approved, the plan changed two things in it: the Slack path shares the GitHub webhook host, so there is no new DNS name or certificate, and the Plane workspace slug becomes a plain chart value like GitHub's, not a key in the Slack secret.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a Plane work item from a Slack message with the `:ticket:` reaction or an `@Plane [IDENTIFIER] [title]` mention in its thread, into the project linked to the channel or the one named.

**Architecture:** The existing `plane/majelan/slack.py` becomes the package `plane/majelan/slack/` (same public names). A public Events API view verifies Slack's signature, stores a `SlackEvent` and enqueues a Celery task, like the GitHub webhook; when the database is down it posts an ephemeral "Plane is offline" with the bot token only and answers 200. The task fetches the source message or thread, resolves project and creator, dedupes on `SlackWorkItemSource` under a row lock, creates the item through `IssueCreateSerializer` impersonating the creator, and replies in Slack. A Project settings > Slack page links channels to the project.

**Tech Stack:** Django 5.2 / DRF, Celery on SQS, `slack-sdk==3.27.1` (already installed), Next.js + SWR (apps/web), Helm chart in plane-infrastructure.

**Spec:** `docs/superpowers/specs/2026-12-11-slack-ticket-creation-design.md`

## Global Constraints

- Settings from the environment, read on every call: `MX_SLACK_BOT_TOKEN`, `MX_SLACK_SIGNING_SECRET`, `MX_SLACK_WORKSPACE_SLUG`. Slack features are off (endpoint 404, settings API 404) unless token and signing secret are both set.
- Public path `/api/majelan/slack/events/`: no authentication, no throttle, no database access before the signature check. Signature `v0=` + HMAC-SHA256 of `v0:{X-Slack-Request-Timestamp}:{raw body}`; timestamps older than 300 s are rejected (401).
- Triggers: `reaction_added` with `reaction == "ticket"` on `item.type == "message"`; `app_mention` with `thread_ts`. Events from bots (`bot_id` set) are ignored.
- Creator: Slack user → `users.info` email → `User` (case-insensitive email) → active `ProjectMember` of the target project with role >= 15. Guests and non-members create nothing.
- Title: mention title, else first non-empty line of the source stripped of markup, cut at 255 characters.
- Link: `IssueLink` titled `Slack thread` to the message permalink.
- Dedupe key `(team_id, channel_id, message_ts, project)`; `message_ts` is the reacted message, or the thread's first message for a mention. A deleted linked item allows a new one.
- Every refused or failed trigger gets an ephemeral reply; a created item is never rolled back because a Slack call failed.
- Night path within Slack's 3 s: the chart sets `PGCONNECT_TIMEOUT=2` (libpq; no connect timeout is configured today, `settings/common.py:236`), and the offline ephemeral is posted from a daemon thread so the 200 never waits on Slack.
- Offline copy (exact): `Plane is offline at night (20:00–06:30) and on weekends; add the reaction again tomorrow morning.`
- Migration `majelan/0006_slack` (depends on `0005_page_reviewers`) is applied only with the user's explicit go.
- English for code, comments, docs; fork files carry the 3-line majelanX copyright/SPDX header; i18n in `en` and `fr` only; upstream files touched are listed in `docs/fork/upstream-patches.md`.
- Public repo: no channel ids, project keys or people in code, tests or docs.
- API tests: `docker compose -f docker-compose-test.yml run --rm --build api-tests pytest plane/tests/unit/majelan plane/tests/contract/app/majelan` (from the container: memory `plane-api-tests-and-commits-from-container`). Commits go through `run-on` in the worktree.

## Review Focus

0. A trigger at night while RDS is stopped: the connect fails after 2 s and the 200 goes out at once, the Slack call runs after it; a slow connect must not push Slack into retries and auto-disable. Test in Task 3.
1. A `:ticket:` reaction on a reply inside a thread: `conversations.history` does not return replies, so the task must find the reply itself (fallback to `conversations.replies`) and key it on the reply's `ts`, reply in that thread. Test in Task 4.
2. Two people react within the same second: exactly one work item, the second gets the "already created" ephemeral. Test in Task 4 (second run on an existing source row).
3. Slack retries an event that took longer than 3 s (`X-Slack-Retry-Num: 1`, same `event_id`): no second task. Test in Task 3.
4. The mention text holds only `@Plane` and a word that is not an identifier (`@Plane fix login`): the word stays in the title, the linked project is used. Test in Task 2.
5. A Slack call that fails after the item is created (`chat.postMessage` raises): the item and link stay, the event is marked processed, no exception escapes. Test in Task 4.

---

### Task 1: Package, config and schema

**Files:**
- Move: `apps/api/plane/majelan/slack.py` → `apps/api/plane/majelan/slack/__init__.py` (`git mv`, content unchanged)
- Create: `apps/api/plane/majelan/slack/config.py`, `apps/api/plane/majelan/slack/models.py`
- Create: `apps/api/plane/majelan/migrations/0006_slack.py` (`makemigrations majelan`, then the fork header)
- Modify: `apps/api/plane/majelan/models.py` (append `from plane.majelan.slack.models import *`, as for github)
- Test: `apps/api/plane/tests/unit/majelan/slack/__init__.py`, `test_config.py`; move `tests/unit/majelan/test_slack.py` → `tests/unit/majelan/slack/test_dm.py` (patch targets `plane.majelan.slack.*` stay valid)

**Interfaces:**
- Produces: `SlackConfig(bot_token: str, signing_secret: bytes, workspace_slug: str)` frozen dataclass; `get_config() -> SlackConfig | None`.
- Produces models (all `BaseModel`, tables prefixed `majelan_slack_`):
  - `SlackChannelLink(workspace FK db.Workspace, project FK db.Project related_name="majelan_slack_channels", channel_id CharField(32), channel_name CharField(255))`, `UniqueConstraint(["workspace","channel_id"], condition=Q(deleted_at__isnull=True), name="majelan_slack_channel_unique")`.
  - `SlackEvent(event_id CharField(64, unique), type CharField(32), payload JSON, processed_at DateTime null, error TextField blank)`.
  - `SlackWorkItemSource(team_id CharField(32), channel_id CharField(32), message_ts CharField(32), project FK db.Project, issue FK db.Issue null on_delete=SET_NULL, permalink TextField blank)`, `UniqueConstraint(["team_id","channel_id","message_ts","project"], name="majelan_slack_source_unique")`.

- [ ] **Step 1: Write the failing tests** in `test_config.py`: `test_off_without_signing_secret` (token set, secret empty → `None`), `test_off_without_token`, `test_reads_env` (`get_config().signing_secret == b"sec"`, `workspace_slug == "test-workspace"`).
- [ ] **Step 2: Run them**, expect FAIL (module not found).
- [ ] **Step 3: Implement** the move, `config.py`, models, migration 0006.
- [ ] **Step 4: Run** `pytest plane/tests/unit/majelan/slack`, expect PASS (including the moved DM tests).
- [ ] **Step 5: Commit** `feat(slack): add Slack event, channel link and work item source models`.

### Task 2: Slack text helpers

**Files:**
- Create: `apps/api/plane/majelan/slack/text.py`
- Test: `apps/api/plane/tests/unit/majelan/slack/test_text.py` (pure functions, no database)

**Interfaces:**
- Produces:
  - `parse_mention(text: str, identifiers: set[str]) -> tuple[str | None, str]`: drops the first `<@U…>` token; the next word is the identifier when its uppercase is in `identifiers` (already uppercase); returns `(identifier, title)` with the rest trimmed.
  - `plain(text: str, names: dict[str, str]) -> str`: Slack mrkdwn to plain text (`<@U1>` → `@Name`, `<#C1|name>` → `#name`, `<url|label>` → `label`, `<url>` → `url`, `&amp; &lt; &gt;` unescaped, `*_~` emphasis markers removed).
  - `title_from(text: str, names: dict[str, str]) -> str`: first non-empty line of `plain(...)`, cut at 255.
  - `to_html(messages: list[tuple[str | None, str]], names: dict[str, str]) -> str`: one `<p>` per message, prefixed `<strong>Author</strong>: ` when the author is given; line breaks → `<br>`; links → `<a href>`; everything HTML-escaped.
  - `user_ids(text: str) -> set[str]`: ids of `<@U…>` mentions, for name lookup.

- [ ] **Step 1: Write the failing tests:** `parse_mention("<@UB> INFRA Fix login", {"INFRA"}) == ("INFRA", "Fix login")`; `parse_mention("<@UB> infra", {"INFRA"}) == ("INFRA", "")`; `parse_mention("<@UB> fix login", {"INFRA"}) == (None, "fix login")`; `plain("<@U1> see <https://x.io|doc> &amp; *bold*", {"U1": "Ann"}) == "@Ann see doc & bold"`; `title_from("\n\n" + "a" * 300, {}) == "a" * 255`; `to_html([("Ann", "<script>\nx")], {})` contains `&lt;script&gt;<br>x` and `<strong>Ann</strong>`; `to_html([(None, "<https://x.io|doc>")], {})` contains `<a href="https://x.io">doc</a>`.
- [ ] **Step 2: Run them**, expect FAIL.
- [ ] **Step 3: Implement** with `re` and `html.escape`; links whose URL is not `http(s)://` or `mailto:` render as text.
- [ ] **Step 4: Run them**, expect PASS.
- [ ] **Step 5: Commit** `feat(slack): convert Slack messages to work item title and description`.

### Task 3: Events endpoint

**Files:**
- Create: `apps/api/plane/majelan/slack/events.py`
- Modify: `apps/api/plane/majelan/app/urls.py` (one `path("majelan/slack/events/", SlackEventsEndpoint.as_view(), name="majelan-slack-events")` next to the GitHub webhook)
- Test: `apps/api/plane/tests/unit/majelan/slack/test_events.py`, `conftest.py` (autouse `slack_env` monkeypatching the three env vars, secret `"s3cret"`, slug `"test-workspace"`, LocMem cache; re-import `project`, `states`, `other_project`, `celery_eager` from `tests/contract/api/majelan/conftest.py` like `github/conftest.py`)

**Interfaces:**
- Consumes: `get_config()`, `SlackEvent` (Task 1); `process_slack_event` (Task 4: create a stub `@shared_task def process_slack_event(event_pk: str)` in `slack/tasks.py` now, Task 4 fills it).
- Produces: `verify_signature(secret: bytes, timestamp: str | None, body: bytes, header: str | None, now: float | None = None) -> bool`; `post_ephemeral_offline(config, event: dict) -> None` (channel = `event["channel"]` or `event["item"]["channel"]`, user = `event["user"]`, `thread_ts` when present; `WebClient(token, timeout=2)`; swallows every error).

- [ ] **Step 1: Write the failing tests** (`@pytest.mark.django_db`, `sign()` helper computing the header):
  - `test_404_when_off` (signing secret unset);
  - `test_bad_signature_401_without_query` (`django_assert_num_queries(0)`), `test_stale_timestamp_401` (timestamp now − 301);
  - `test_url_verification_echoes_challenge` → 200 `{"challenge": "c"}`;
  - `test_ignored_events_200_nothing_stored`: `reaction_added` with `reaction="eyes"`, `app_mention` with `bot_id`, `message` event → 200, `SlackEvent.objects.count() == 0`;
  - `test_trigger_stored_and_enqueued_once`: same `event_id` posted twice, second with `HTTP_X_SLACK_RETRY_NUM="1"` → both 200, one row, `delay` called once (`django_capture_on_commit_callbacks(execute=True)`);
  - `test_db_down_posts_offline_and_200`: `get_or_create` raises `OperationalError` → 200 and `chat_postEphemeral` called with the exact offline copy and `user`;
  - `test_db_down_does_not_wait_on_slack` (Review Focus 0): `chat_postEphemeral` blocks on an `Event` the test sets only after the response is returned → the view still answers 200.
- [ ] **Step 2: Run them**, expect FAIL.
- [ ] **Step 3: Implement** `SlackEventsEndpoint(APIView)` with `authentication_classes = []`, `permission_classes = [AllowAny]`, `throttle_classes = []`, body parsed with `json.loads(request.body)`; store `type`, `payload` (the whole envelope: `team_id`, `event`, `event_id`); `except (OperationalError, InterfaceError)` → offline ephemeral, 200.
- [ ] **Step 4: Run them**, expect PASS.
- [ ] **Step 5: Commit** `feat(slack): receive Slack events on a public signed endpoint`.

### Task 4: Processing task

**Files:**
- Create: `apps/api/plane/majelan/slack/tasks.py` (replace the stub), `apps/api/plane/majelan/slack/workitems.py`
- Modify: `apps/api/plane/majelan/tasks.py` (`from plane.majelan.slack.tasks import *`), `apps/api/plane/celery.py` (beat `purge_slack_events`: a crontab with the same hour as `purge_github_deliveries`, minute + 5, in the same block, so it stays in the daytime window where the database runs)
- Test: `apps/api/plane/tests/unit/majelan/slack/test_tasks.py` (fake `WebClient` via `mocker.patch("plane.majelan.slack.tasks.WebClient")`, payload builders in `slack/payloads.py`)

**Interfaces:**
- Consumes: Task 1 models and config, Task 2 text helpers, `track_as` (`plane.majelan.api.epics`), `IssueCreateSerializer`, `crum.impersonate`, `issue_activity` (`link.activity.created`, as `app/views/issue/link.py:62`).
- Produces:
  - `process_slack_event(event_pk: str)`: lock `SlackEvent` with `select_for_update` and `processed_at__isnull=True` (as `process_github_delivery`), run `handle(config, envelope)`, store `error` via `log_exception` on failure, set `processed_at`.
  - `create_work_item(project, user, title: str, description_html: str, permalink: str) -> Issue` in `workitems.py`: `with impersonate(user)`: `IssueCreateSerializer(data={"name", "description_html"}, context={"project_id", "workspace_id", "default_assignee_id"}).save()`, then `IssueLink(title="Slack thread", url=permalink)`; then `track_as(str(user.id), settings.WEB_URL, slug, project.id, issue.id, data, None)`, the link activity and `issue_description_version_task` with the arguments of `base.py:491`.
  - `purge_slack_events()`: delete rows older than 30 days.
- Reply rules (exact behaviour of `handle`):
  - Source: reaction → `conversations.history(channel, latest=ts, inclusive=True, limit=1)`; when the returned `ts` differs, `conversations.replies(channel, ts=ts, latest=ts, inclusive=True, limit=1)` and take the message with that `ts`. Mention → `conversations.replies(channel, ts=thread_ts, limit=200)`, messages with `ts < mention ts`, no `bot_id`; key on `thread_ts`.
  - Project: `parse_mention` identifier (projects of `MX_SLACK_WORKSPACE_SLUG`) → else `SlackChannelLink` of the channel → else ephemeral "channel not linked, use `@Plane IDENTIFIER`".
  - Creator lookup fails → ephemeral "no Plane account"; not a member/admin → ephemeral "no access" (or "already has a work item in a project you cannot access" when a source row with a live issue exists).
  - Live issue = `source.issue_id` set and `Issue.all_objects` row has `deleted_at is None` (issues are soft-deleted, so `SET_NULL` does not fire).
  - Under `transaction.atomic()`: `get_or_create` the source row, re-read it `select_for_update`; live issue → ephemeral "already created" with key and link; else create, store issue and permalink (`chat.getPermalink`).
  - Created in the linked project → `chat.postMessage(thread_ts=<thread root or message ts>, text="KEY-123 Title <url>")`; forced other project → ephemeral confirmation plus `reactions.add("white_check_mark")`.
  - Mention without `thread_ts` → ephemeral usage hint, nothing created.
  - Slack replies run after the commit, each wrapped so an exception is logged and swallowed.
  - Names: `users.info` cached a day under `majelan:slack:name:{id}`.

- [ ] **Step 1: Write the failing tests** (eager Celery, `project` fixture identifier `MJP`, member `create_user` with email matched by the fake `users.info`):
  - `test_reaction_creates_item_in_linked_project`: one `Issue` named from the first line, `created_by == create_user`, state is the project default, one `IssueLink` titled `Slack thread`, thread `chat_postMessage` contains `MJP-`;
  - `test_reaction_on_thread_reply` (Review Focus 1): history returns another `ts`, replies returns the target; source `message_ts` is the reply's;
  - `test_mention_builds_description_from_thread`: description has one `<p>` per earlier message, excludes the mention and bot messages;
  - `test_mention_identifier_targets_other_project`: item in `other_project`, ephemeral confirmation, `reactions_add` with `white_check_mark`, no `chat_postMessage`;
  - `test_mention_word_not_identifier` (Review Focus 4);
  - `test_second_trigger_replies_existing` (Review Focus 2): one issue, ephemeral with the existing key;
  - `test_deleted_item_allows_new_one`: delete with `issue.delete()` (the soft delete), then a new trigger creates a second issue;
  - `test_guest_creates_nothing`, `test_unknown_email_creates_nothing`, `test_unlinked_channel_creates_nothing`: each one ephemeral, zero issues;
  - `test_mention_outside_thread_usage_hint`;
  - `test_reply_failure_keeps_item` (Review Focus 5): `chat_postMessage` raises `SlackApiError` → issue exists, `processed_at` set, `error == ""`;
  - `test_purge_slack_events`.
- [ ] **Step 2: Run them**, expect FAIL.
- [ ] **Step 3: Implement** `tasks.py` and `workitems.py`.
- [ ] **Step 4: Run** the whole majelan suite, expect PASS.
- [ ] **Step 5: Commit** `feat(slack): create work items from Slack reactions and mentions`.

### Task 5: Channel settings API

**Files:**
- Create: `apps/api/plane/majelan/slack/views.py`
- Modify: `apps/api/plane/majelan/app/urls.py`
- Test: `apps/api/plane/tests/contract/app/majelan/test_slack_endpoints.py`

**Interfaces:**
- Produces (404 when Slack is off or `slug != workspace_slug`, like `github/views.py:config_for`):
  - `GET P + "slack/channels/"` (`allow_permission([ROLE.ADMIN])`) → `[{"id", "channel_id", "channel_name"}]`.
  - `POST P + "slack/channels/"` `{"channel_id", "channel_name"}` (admin) → 201; 409 `{"project": {"id", "identifier", "name"}}` when linked to another project; 200 when already linked to this one.
  - `DELETE P + "slack/channels/<uuid:link_id>/"` (admin) → 204.
  - `GET P + "slack/available-channels/"` (admin) → `[{"id", "name", "is_private", "project": {...} | None}]`: `conversations.list(types="public_channel,private_channel", exclude_archived=True)` paged; private channels only when `is_member` and the admin's Slack id (`slack_user_id(email)`) is in `conversations.members`; cached 10 min per (workspace, admin); refreshes `channel_name` of linked rows that changed.

- [ ] **Step 1: Write the failing tests:** admin lists, links, unlinks; member gets 403; link to a channel of `other_project` → 409 with its identifier; available channels hides a private channel the admin is not in; 404 with the env unset.
- [ ] **Step 2: Run them**, expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them**, expect PASS.
- [ ] **Step 5: Commit** `feat(slack): link Slack channels to a project`.

### Task 6: Project settings > Slack page

**Files:**
- Create: `packages/types/src/majelan/slack.ts` (export from the majelan index), `apps/web/services/majelan/slack.service.ts`, `apps/web/components/majelan/slack/project-settings.tsx`, `apps/web/app/(all)/[workspaceSlug]/(settings)/settings/projects/[projectId]/features/slack/{page,header}.tsx`
- Modify (upstream, list in `upstream-patches.md`): `apps/web/app/routes/core.ts`, `packages/constants/src/settings/project.ts` (key `slack`, `href: /features/slack`, `access: [ADMIN]`, `EXECUTION` group after `github`), `apps/web/components/settings/project/sidebar/item-icon.tsx`, `packages/i18n/src/locales/{en,fr}/project-settings.json` (`project_settings.slack.*`)

**Interfaces:**
- Consumes: Task 5 endpoints. Follows `components/majelan/github/project-settings.tsx` and the github route files line for line (SWR, `NotAuthorizedView` for non-admins, `rethrow`).
- Page content: linked channels with a remove button; "Add channel" picker from available channels, a channel of another project shown disabled with its identifier; a note that the app must be invited (`/invite @Plane`) and the usage (`:ticket:` reaction, `@Plane IDENTIFIER title` in a thread).

- [ ] **Step 1: Implement** the files above.
- [ ] **Step 2: Run** type check and lint for web (memory `plane-web-checks-in-container-clone`); expect no new error and lint warnings not above the 412 baseline.
- [ ] **Step 3: Commit** `feat(slack): add the Project settings Slack page`.

### Task 7: Docs and infrastructure

**Files:**
- Create: `docs/fork/slack.md` (reference: 5-line summary, triggers, rules, settings, Slack app setup)
- Modify: `docs/fork/README.md`, `docs/fork/upstream-patches.md`, `docs/fork/page-comments.md` (point to `slack.md` for app setup)
- Modify in `Infrastructure/plane-infrastructure` (own branch and PR): `charts/plane/values.yaml` (`MX_SLACK_SIGNING_SECRET: '{{ index . "slack_signing_secret" | toString }}'`, `MX_SLACK_WORKSPACE_SLUG: majelanx` literal like `MX_GITHUB_WORKSPACE_SLUG`, `PGCONNECT_TIMEOUT: "2"`), `charts/plane/templates/ingress-github-webhook.yaml` (second `Exact` path `/api/majelan/slack/events/` on the same host; update the header comment), `charts/plane/tests/check.sh` (expect both paths), `README.md` (secret key, path); team wiki usage page.

Decision taken here: the Slack path shares the GitHub webhook host (no new DNS name or certificate), and the workspace slug is a literal chart value like GitHub's rather than a secret key; update the spec's Settings section accordingly.

- [ ] **Step 1: Write** the docs and the chart changes.
- [ ] **Step 2: Run** `charts/plane/tests/check.sh`, expect PASS; `helm template` shows both paths.
- [ ] **Step 3: Commit** each repo (`docs: describe creating work items from Slack`, `feat(chart): expose the Slack events path`).

### Release (after review, not a task)

Merge the fork PR, release `v1.5.1-mx.16`, ask the user's go for migration 0006, sync plane-app (memory `plane-release-post-deploy-checks`), merge the plane-infrastructure PR. Then the Slack admin adds the scopes, Event Subscriptions on `https://plane-github.majelanx.com/api/majelan/slack/events/`, reinstalls and puts `slack_signing_secret` in the secret; restart api/worker.
