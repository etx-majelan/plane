# Slack parity (INFRA-102) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the fork's Slack app offers every feature of docs.plane.so/integrations/slack except the AI agent.

**Architecture:** extend the Django module `apps/api/plane/majelan/slack/` (models in the `majelan` app, signed public endpoints, Celery tasks), add one hook call in `issue_activity`, and a Slack page under Workspace settings > Integrations in `apps/web`.

**Tech Stack:** Django 4 / DRF, Celery, slack-sdk 3.27.1 (pinned), cryptography (Fernet), React + MobX (apps/web), Block Kit.

**Spec:** `docs/superpowers/specs/2026-12-12-slack-parity-design.md`; official behaviour and labels: https://docs.plane.so/integrations/slack.

## Global Constraints

- Copy is the official guide's, verbatim: "Create a Work Item", "Link Work Item", "Add as" (Work Item / Intake), "Thread Sync", "Project Notifications", "Configure Slack Channel", "Notify when", "When a work item is created", "When a work item state changes", "When a comment is created on a work item", "When a work item is marked cancelled or done", "Reply", "View in Plane", "View Work Item", "Add me to Assignees", "Edit", "Save Changes", "Create Work Item", "Connect your personal account", "Get notified in Slack DMs for important updates, reminders, and alerts just for you".
- Every Slack-originated action runs as the matched Plane user (connection first, else active account by email) and checks the same project role the web requires (member, role >= 15, for create/comment/edit); guests and strangers get an ephemeral refusal.
- No DB access before `verify_signature` (existing in `events.py`) passes; a DB error answers Slack within 3 s with the offline copy.
- Existing behaviour stays: `:ticket:`, `@Plane`, channel links in Project settings > Slack, page-comment DMs.
- Settings: `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `MX_SLACK_SIGNING_SECRET`, `MX_SLACK_WORKSPACE_SLUG`; bot token = stored installation, else `MX_SLACK_BOT_TOKEN`.
- Python lines <= 120; copyright header of the fork on new files; English comments, 1-3 lines.
- Tests: `apps/api/plane/tests/unit/majelan/slack/` (reuse its `conftest.py`, `payloads.py`) and `plane/tests/contract/app/majelan/` for HTTP endpoints; run with `/root/work/bin/plane-wt-test <paths>` (rsyncs the worktree into ~/plane-ps and runs pytest in the Docker test stack) and ruff via uvx (see memory plane-api-tests-and-commits-from-container).

## Review Focus

- A Slack user with no Plane account, or a guest, using the shortcut/command/buttons: ephemeral refusal, nothing created (test in Tasks 3, 6, 7).
- A comment created from Slack must not be posted back to the same thread (echo loop) — test in Task 6.
- Database stopped: `/plane`, shortcuts and interactivity answer the offline copy in < 3 s with no exception — test in Task 3.
- A Slack thread linked to a work item that is later deleted: sync and buttons answer "work item not found", no crash — test in Tasks 5 and 6.
- Project Notifications for a project the channel is not allowed to see is configured by an admin only; uninstall removes stored tokens — test in Task 2.

---

### Task 1: Installation, connections and token resolution

**Files:**
- Modify: `apps/api/plane/majelan/slack/models.py`, `config.py`, `__init__.py` (`slack_client` uses the resolver)
- Create: `apps/api/plane/majelan/slack/tokens.py`, `apps/api/plane/majelan/slack/identity.py`, migration `apps/api/plane/majelan/migrations/00NN_slack_parity.py` (next number)
- Test: `apps/api/plane/tests/unit/majelan/slack/test_slack_identity.py`

**Interfaces (produces):**
- Models: `SlackInstallation(workspace FK unique, team_id, team_name, bot_user_id, bot_token_enc, installed_by FK User)`, `SlackUserConnection(workspace FK, user FK, slack_user_id, user_token_enc, dm_notifications bool default False; unique (workspace,user))`, `SlackThreadLink(issue FK CASCADE, project FK, team_id, channel_id, thread_ts, sync bool, last_synced_ts str blank; unique (issue, channel_id, thread_ts))`, `SlackProjectNotification(workspace FK, project FK unique, channel_id, channel_name, on_created, on_state_change, on_comment, on_done_or_cancelled bool)`. Comments are written as `IssueComment(external_source="slack", external_id=<channel>:<ts>)`.
- `tokens.encrypt(text: str) -> str`, `tokens.decrypt(value: str) -> str` (Fernet, key derived from `settings.SECRET_KEY` by SHA-256 + urlsafe base64).
- `config.bot_token(workspace_slug: str | None = None) -> str | None` (installation, else env), `config.oauth() -> tuple[str, str] | None` (client id, secret).
- `identity.plane_user(team_id: str, slack_user_id: str, client) -> User | None` (connection, else `users_info` email); `identity.can_write(user, project) -> bool` (active member role >= 15).

- [ ] Tests: `test_encrypt_roundtrip`, `test_bot_token_prefers_installation_then_env`, `test_plane_user_prefers_connection`, `test_plane_user_by_email_case_insensitive`, `test_guest_cannot_write`.
- [ ] Run, see them fail; implement; `makemigrations majelan` through plane-ps; run, pass; ruff; commit `feat(slack): store installation, connections and thread links`.

### Task 2: OAuth install, personal connection and settings API

**Files:**
- Create: `apps/api/plane/majelan/slack/oauth.py`, `apps/api/plane/majelan/slack/settings_views.py`; Modify: `apps/api/plane/majelan/app/urls.py`
- Test: `apps/api/plane/tests/unit/majelan/slack/test_slack_oauth.py`

**Interfaces (produces):** routes
- `GET /api/majelan/slack/team/auth/?workspace=<slug>` (workspace admin) and `GET /api/majelan/slack/user/auth/?workspace=<slug>` (workspace member) redirect to `https://slack.com/oauth/v2/authorize` with the manifest's bot / user scopes and `state` = `django.core.signing.dumps({"u": user_id, "w": slug, "k": "team"|"user"})`, salt `majelan-slack-oauth`, max age 600 s.
- `GET /api/majelan/slack/team/auth/callback/` and `.../user/auth/callback/`: check state user == request.user, call `oauth.v2.access`, upsert `SlackInstallation` / `SlackUserConnection` (`authed_user.id`, `authed_user.access_token`), redirect to `<WEB_URL>/<slug>/settings/integrations/slack`.
- `api/workspaces/<slug>/majelan/slack/` GET `{installed, team_name, can_install, connection: {slack_user_id, dm_notifications} | null}`; DELETE (admin) uninstalls: `auth.revoke` best effort, delete installation and all connections of the workspace.
- `.../slack/connection/` PATCH `{dm_notifications}`, DELETE (disconnect, `auth.revoke` best effort).
- `.../slack/project-notifications/` GET/POST, `.../<id>/` PATCH (event booleans only)/DELETE — admin; POST refuses a project already mapped (409) and a channel not in `visible_channels` (400); GET lists `available_projects` without a mapping.

- [ ] Tests: `test_state_bound_to_user`, `test_team_callback_stores_installation` (mock `WebClient.oauth_v2_access`), `test_member_cannot_install`, `test_uninstall_deletes_tokens`, `test_one_channel_per_project`, `test_patch_changes_events_only`.
- [ ] Fail, implement, pass, ruff, commit `feat(slack): OAuth install, personal connection and settings API`.

### Task 3: Public interactivity endpoints and the Create a Work Item modal

**Files:**
- Create: `apps/api/plane/majelan/slack/interactive.py` (endpoints `SlackCommandEndpoint`, `SlackActionEndpoint`, `SlackOptionsEndpoint`), `apps/api/plane/majelan/slack/modals.py` (Block Kit builders), `apps/api/plane/majelan/slack/create.py`
- Modify: `apps/api/plane/majelan/app/urls.py` (`majelan/slack/command/`, `action/`, `options/`), `workitems.py` (accept `label_ids`, `assignee_ids`, `state_id`, `priority`, `as_intake`)
- Test: `apps/api/plane/tests/unit/majelan/slack/test_slack_create.py`

**Interfaces:**
- Consumes: Task 1 `identity`, `config.bot_token`.
- Produces: `modals.create_view(projects, project=None, message_text="", private_metadata: dict) -> dict` (callback_id `create_work_item`; blocks `project` static_select with `dispatch_action`, `add_as` radio only if `project.intake_view`, `title`, `description`, then for work item `labels` / `state` / `priority` / `assignees` and `thread_sync` checkbox); `create.submit(payload) -> dict | None` (returns `response_action: errors` on validation failure); `workitems.create_work_item(project, user, title, description_html, permalink=None, **fields) -> Issue`; intake path mirrors `app/views/intake/base.py:230` (triage state, `IntakeIssue` source `IN_APP`).
- Shortcut `issue_shortcut` and `/plane` call `views.open` inside the request; `block_actions` on `project` / `add_as` call `views.update`; label/state/assignee options are `static_select` from the chosen project (<=100 items; `external_select` via `options/` if more). On submission the item is created in a Celery task, the confirmation "Created <KEY> <title> <link>" is posted in the source thread (shortcut) or as an ephemeral (command), and `thread_sync` creates `SlackThreadLink(sync=True)`.
- Offline: any `OperationalError`/`InterfaceError` → `/plane` answers `{"response_type":"ephemeral","text": OFFLINE_COPY}`; shortcuts open a one-section modal with the same copy.

- [ ] Tests: `test_shortcut_opens_modal_with_message_prefilled`, `test_project_change_updates_view`, `test_add_as_only_when_intake_on`, `test_submit_creates_work_item_with_fields`, `test_submit_creates_intake_request`, `test_stranger_gets_refusal`, `test_offline_command_answers_ephemeral`, `test_bad_signature_401`.
- [ ] Fail, implement, pass, ruff, commit `feat(slack): Create a Work Item shortcut and /plane`.

### Task 4: Link Work Item

**Files:** Modify `interactive.py`, `modals.py`; Create `apps/api/plane/majelan/slack/cards.py`; Test `test_slack_link.py`

**Interfaces:** `modals.link_view(private_metadata) -> dict` (callback_id `link_work_item`, `external_select` `work_item` with `min_query_length` 1); options search reuses the logic of `api/views/issue.py` `IssueSearchEndpoint` (name icontains, `KEY-123`, sequence id) limited to projects the user can read, 20 results, label `KEY-N title`. `cards.work_item_blocks(issue) -> list` (title, key, state, priority, assignees, buttons `View in Plane`, `Add me to Assignees`, `Edit`) — reused by Tasks 6 and 7. On submit: `SlackThreadLink(sync=False)` unless the work item already has a synced link from creation, post the card in the thread.

- [ ] Tests: `test_search_by_key_and_title`, `test_search_hides_projects_user_cannot_read`, `test_link_posts_card_in_thread`.
- [ ] Fail, implement, pass, ruff, commit `feat(slack): Link Work Item shortcut`.

### Task 5: Thread Sync, Slack to Plane

**Files:** Modify `events.py` (`is_trigger` accepts `message` events with `thread_ts` whose thread has a synced link: check in the task, not before storing — store every threaded non-bot `message` with subtype absent), `tasks.py`; Create `apps/api/plane/majelan/slack/sync.py`; celery beat entry `majelan-slack-thread-catch-up` hourly in `apps/api/plane/celery.py`; Test `test_slack_sync.py`

**Interfaces:** `sync.import_reply(link: SlackThreadLink, message: dict, client) -> IssueComment | None` (idempotent on `external_id`; author mapped by `identity.plane_user`; unmapped or non-member authors: comment posted as the installing user with "<Slack name> on Slack:" prefix; `comment_html` via `text.to_html`); creation side effects as `app/views/issue/comment.py:122-135` (`issue_activity` with `notification=True`, `model_activity`) on commit; `sync.catch_up()` for links with `sync=True` updated in the last 14 days, `conversations.replies(oldest=last_synced_ts)`.

- [ ] Tests: `test_reply_in_synced_thread_becomes_comment`, `test_unsynced_thread_ignored`, `test_same_ts_imported_once`, `test_catch_up_imports_missed_replies`, `test_deleted_issue_is_skipped`.
- [ ] Fail, implement, pass, ruff, commit `feat(slack): sync thread replies to work item comments`.

### Task 6: Plane to Slack — thread posts, project notifications, DMs, Reply

**Files:** Modify `apps/api/plane/bgtasks/issue_activities_task.py` (one call after the `bulk_create` at ~:1632: `on_activities.delay([str(a.id) for a in issue_activities_created])` guarded by `try/except` + `log_exception`, tagged `# majelanX`); Create `apps/api/plane/majelan/slack/outbound.py`; Modify `interactive.py` (`reply` button → modal `reply_comment` → comment); Test `test_slack_outbound.py`

**Interfaces:** `outbound.on_activities(activity_ids: list[str])` Celery task. Per activity:
- `field == "comment"`, `verb == "created"`, comment not `external_source == "slack"`: post in every synced thread of the issue, with the author's user token if connected (`chat.postMessage` as user), else bot with `username`/`icon_url` of the author; to the project's notification channel if `on_comment`, with a `Reply` button (`action_id` `reply`, value = comment issue id).
- `field == "state"`: thread note "<actor> changed state from X to Y" in synced threads; channel post if `on_state_change`, and if the new state group is completed/cancelled and `on_done_or_cancelled`.
- `field == "assignees"`: thread note; DM "You were assigned …" / "You were removed …" to the user if `dm_notifications`.
- issue created (`verb == "created"`, `field is None`): channel post with `cards.work_item_blocks` if `on_created`.
- Mentions in comments and descriptions: compute with `notification_task.get_new_comment_mentions` / `get_new_mentions`; DM each mentioned user with `dm_notifications`, buttons `View Work Item` and `Reply`.

- [ ] Tests: `test_plane_comment_posted_in_synced_thread`, `test_slack_comment_not_echoed`, `test_comment_posted_as_user_when_connected`, `test_state_change_notification_channel`, `test_done_notification_only_for_completed_or_cancelled`, `test_assignment_dm_respects_toggle`, `test_mention_dm`, `test_reply_button_creates_comment_as_user`, `test_reply_refused_for_non_member`.
- [ ] Fail, implement, pass, ruff; run the whole majelan suite (activities hook touches upstream); commit `feat(slack): post Plane activity to Slack threads, channels and DMs`.

### Task 7: Link previews

**Files:** Modify `events.py` (`link_shared` is a trigger), `tasks.py`; Create `apps/api/plane/majelan/slack/unfurl.py`; Modify `interactive.py` (`add_me`, `edit` → modal `edit_work_item` → `Save Changes`, `create_from_card` → create modal with project preselected); Test `test_slack_unfurl.py`

**Interfaces:** `unfurl.parse(url: str) -> tuple[kind, dict] | None` for `<WEB_URL>/<slug>/browse/<KEY>-<n>/`, `/<slug>/projects/<pid>/issues/<iid>`, `/<slug>/projects/<pid>/<tab>/...` (project), `/cycles/<id>`, `/modules/<id>`, `/pages/<id>`; `unfurl.blocks(kind, obj, viewer) -> list`; work item card from `cards`; project: name, members count, lead, `View in Plane`, `Create Work Item`; cycle/module: name, project, status (cycle status from dates), duration, progress (`majelan/progress.py` `progress`), `Create Work Item`; page: title, `View in Plane`, first 100 characters when `access == 0`. Viewer = `identity.plane_user` of the sharer; objects the sharer cannot read are not unfurled. Edit modal fields: title, state, priority, assignees; Save Changes updates through `IssueCreateSerializer`-equivalent update path with `issue_activity` and refreshes via `chat.unfurl` again.

- [ ] Tests: `test_parse_urls`, `test_unfurl_work_item_card_buttons`, `test_no_unfurl_for_unreadable_project`, `test_add_me_to_assignees`, `test_edit_save_changes_updates_state`, `test_cycle_progress`.
- [ ] Fail, implement, pass, ruff, commit `feat(slack): link previews with actions`.

### Task 8: Web — Workspace settings > Integrations > Slack

**Files:** Modify `apps/web/app/routes/core.ts` (routes `:workspaceSlug/settings/integrations` and `:workspaceSlug/settings/integrations/slack`), `packages/constants/src/settings/workspace.ts` (tab "Integrations", visible to admins and members), existing `integrations/page.tsx` (Slack card with **Configure**; personal-connection section for members); Create `apps/web/app/(all)/[workspaceSlug]/(settings)/settings/(workspace)/integrations/slack/page.tsx`, `apps/web/components/majelan/slack/workspace-settings.tsx`, `project-notification-modal.tsx`; Modify `apps/web/services/majelan/slack.service.ts`.

**Interfaces:** consumes Task 2 routes. Page sections: install state (**Install** / **Uninstall**, admins), "Connect your personal account" (**Connect** / **Disconnect**), DM checkbox with the official label, **Project Notifications** table (project, channel, events, edit pencil, trash) and (+) opening **Configure Slack Channel** (Plane Project, Slack Channel, Notify when × 4, **Save**; edit mode changes events only). Install/Connect navigate the window to the API auth URL.

- [ ] `pnpm --filter web check:types` passes; oxlint on changed files adds no warning; commit `feat(slack): workspace Slack settings page`.

### Task 9: Docs, infrastructure and release

- [ ] Rewrite `docs/fork/slack.md` (reference, 5-line summary on top; features, settings, endpoints, manifest link `docs/fork/slack-app-manifest.json`, setup steps); update `docs/fork/README` index if it lists features.
- [ ] plane-infrastructure: Ingress exact paths `/api/majelan/slack/command/`, `/action/`, `/options/`; `SLACK_CLIENT_ID` / `SLACK_CLIENT_SECRET` from keys `slack_client_id` / `slack_client_secret` of `plane-infrastructure/slack`; `check.sh`; README; wiki team guide.
- [ ] Merge fork PR, tag `v1.5.1-mx.17`, bump `planeVersion`, sync `plane-app` (memory plane-release-post-deploy-checks), apply the manifest with the config token, Install from the web, smoke test each feature.
