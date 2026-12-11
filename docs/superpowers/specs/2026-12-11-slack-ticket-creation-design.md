# Design: create work items from Slack messages

Status: draft, 2026-12-11, waiting for the user's review.

**Decision asked:** approve this design. People create a Plane work item from a Slack message with an emoji or an `@Plane` reply in its thread; the item lands in the project linked to the channel, or in the project named after `@Plane`. Slack reaches Plane on one more public path next to the GitHub webhook (chosen by the user over Socket Mode). Before release, a Slack admin adds two scopes and the event subscription, then reinstalls the app; the migration `majelan/0006_slack` needs the user's go.

## Intent

Requests and bug reports arrive in Slack threads and get lost there. The team wants to turn such a message into a Plane work item in one gesture, without leaving Slack, with a link back to the conversation. The fork already has a Slack app of its own (bot user "plane", workspace ETX Majelan) that sends direct messages for page comment mentions ([page-comments.md](../../fork/page-comments.md)); this feature extends that app. Upstream's Slack integration runs in `silo`, which only the paid edition ships.

## Goals

1. Adding the `:ticket:` reaction to a message creates one work item from that message.
2. A message in a thread that mentions the app (`@Plane`, optionally followed by a project identifier and a title) creates one work item from the thread: its first message and the replies posted so far.
3. The project is the one linked to the channel. `@Plane INFRA ...` targets project `INFRA` instead, from any channel the app is in.
4. The person who reacted or mentioned the app is the work item's creator, found by email. A person without a Plane account that is a member of the target project (role member or admin) creates nothing.
5. The app replies in the thread with the work item's key, title and link. A second trigger on the same message replies with the existing work item instead of creating another.
6. Project admins link channels to their project in Project settings > Slack.

## Non-goals

- Syncing comments, states or edits between Slack and Plane, in either direction.
- Slash commands, message shortcuts, modals, or a choice of type, labels, assignees or priority at creation.
- Copying Slack files or images into the work item (the Slack link gives access to them).
- Several Plane workspaces (the one in `MX_SLACK_WORKSPACE_SLUG` serves identifiers, the email lookup and links), several Slack workspaces, or Slack Connect channels shared with other companies.
- Direct messages to the app as a trigger.

## Anti-goals

- Any database access before the Slack signature is verified.
- A work item that the triggering person could not have created in Plane: Slack must never widen Plane access.
- Leaking a work item title in a channel where the target project would not be visible: the reply posts in the thread where the conversation already is, and only after the access check.
- Losing a trigger silently: every refused or failed trigger tells the person, visible only to them.
- Data-specific content (channel ids, project keys, people) in this public repository.

## Constraints

- Plane is VPN-only. The GitHub webhook already reaches it through a second Ingress on the `internet-facing` ALB group (plane-infrastructure), host `plane-github.majelanx.com`, one `Exact` path.
- Plane's RDS stops at 20:00 and starts at 06:30 Paris time on weekdays and stays stopped all weekend. Pods keep running; database calls fail.
- Slack wants an answer within 3 seconds, retries a failed event three times within about 5 minutes (headers `X-Slack-Retry-Num`, `X-Slack-Retry-Reason`), has no replay API, and turns off an app's event delivery when it fails more than 95% of events over 60 minutes.
- Celery runs on SQS (at-least-once delivery, ids in messages, idempotent tasks).
- The app sees reactions and messages only in channels it is a member of. Its current scopes: `chat:write`, `users:read`, `users:read.email`, `reactions:read`, `reactions:write`, `channels:read`, `groups:read`, `app_mentions:read`. Reading a reacted message or a thread also needs `channels:history` and `groups:history`.
- Fork code lives in `apps/api/plane/majelan` and `apps/web/components/majelan`; upstream files get small patches listed in `docs/fork/upstream-patches.md`. Migrations are applied only after the user's explicit go.

## Approaches considered

1. **Events API on one more public path (chosen by the user).** Slack posts events to `/api/majelan/slack/events/`, served by the same public Ingress as the GitHub webhook and verified the same way (signing secret, HMAC). It reuses a pattern that already runs, and Plane keeps one public entry point.
2. **Socket Mode.** A long-running pod holds a WebSocket to Slack; nothing is exposed. Costs a new Deployment always running, an app-level token, and events silently lost while the pod is down.
3. Polling channels for reactions was ruled out: rate limits, delay, and the app would need history access to every linked channel all the time.

## Behaviour

### Triggers

- `reaction_added` with reaction `ticket`, on a message (`item.type == "message"`), in a channel. The source is that message. Reactions on files and in DMs are ignored.
- `app_mention` in a thread (`thread_ts` present). The source is the thread: its first message, then each reply up to the mention, excluding the mention itself and messages from bots. An `app_mention` outside a thread replies with a one-line usage hint, visible only to the author, and creates nothing.
- Mention text: `@Plane [IDENTIFIER] [title]`. The first word after the mention is a project identifier when it matches one in the workspace exactly (case-insensitive); the rest, trimmed, is the title.

### Target project

1. The identifier from the mention, when there is one.
2. Otherwise the project linked to the channel.
3. Otherwise nothing is created and the person is told the channel is not linked (with the `@Plane IDENTIFIER` form as the way out).

A channel links to at most one project; a project can have several channels.

### Who creates

Slack user → `users.info` → email → Plane `User` with that email (case-insensitive) → active `ProjectMember` of the target project with role member or admin. Guests and non-members create nothing; the message says they have no access to that project, without naming its items. The work item's `created_by` is that user.

### Work item content

- Title: the mention's title when given; otherwise the first non-empty line of the source message, stripped of Slack markup, cut at 255 characters (my call).
- Description: the source text converted to simple HTML (paragraphs, line breaks, links, `<@U..>` mentions resolved to display names), then a footer: "From Slack: #channel, posted by Name" with the message permalink (`chat.getPermalink`). For a thread, each message is a paragraph prefixed with its author.
- State, priority and the rest: the project's defaults, as an item created in the app.
- A link (`IssueLink`) to the Slack permalink, titled "Slack thread" (my call), so it shows in the Links section.
- Created through the same code path as the app's create endpoint, so activity, notifications and Plane's outgoing webhooks follow.

### Replies in Slack

- Created: a thread reply "KEY-123 Title" with the work item URL when the target project is the one linked to the channel. When `@Plane IDENTIFIER` targets another project, the confirmation is visible only to the person, so a channel never sees items of a project it is not linked to (my call, from the anti-goal on leaks); the app also adds the `white_check_mark` reaction to the source message (uses the existing `reactions:write`; my call).
- Already created: a thread reply visible only to the person (`chat.postEphemeral`) with the existing item.
- Refused or failed: a message visible only to the person saying why (no Plane account, no access, channel not linked, unknown identifier, Plane offline, unexpected error).
- Night and weekend: when the database is unreachable, the view posts the ephemeral "Plane is offline at night (20:00–06:30) and on weekends; add the reaction again tomorrow morning" and answers 200, so Slack neither retries nor counts a failure.

### Deduplication

One work item per source message and project, keyed on `(team_id, channel_id, message ts, project)` (my call) where the message is the reacted message or, for a mention, the thread's first message. A reaction on the thread's first message and a mention in its thread therefore resolve to the same work item when they target the same project; `@Plane OTHER` on an already converted thread creates an item in OTHER. A second trigger by someone without access to the existing item's project gets "this message already has a work item in a project you cannot access", without key or title. If the linked work item was deleted, a new trigger creates a new one.

## Data (app `majelan`, migration `0006_slack`)

- `SlackChannelLink`: workspace, project, `channel_id` (unique per workspace), `channel_name` (display, refreshed when listed), created_by.
- `SlackEvent`: `event_id` (unique), `type`, `payload`, `processed_at`, `error`. Same role as `GithubDelivery`: Slack retries and SQS redeliveries process once.
- `SlackWorkItemSource`: `team_id`, `channel_id`, `message_ts`, project (unique together), issue (FK, `SET_NULL`), permalink.

## Request flow

1. `POST /api/majelan/slack/events/` with no authentication and no throttle. 404 when Slack is off (no bot token or no signing secret).
2. Verify `X-Slack-Signature` over `v0:{timestamp}:{raw body}` with the signing secret; reject timestamps older than 5 minutes. 401 otherwise.
3. `url_verification`: answer the challenge.
4. Ignore (200) events other than the two triggers, events from bots, and reactions other than `ticket`.
5. Store a `SlackEvent` (get or create on `event_id`); on create, enqueue the processing task on commit; answer 200. On a database error, post the "Plane is offline" ephemeral (token only, no database) and answer 200.
6. The task fetches the source (`conversations.history` with `latest`, `inclusive`, `limit=1`, or `conversations.replies`), resolves project and creator, checks deduplication under a row lock, creates the work item and link, and replies in Slack. Slack API errors are logged and end in the ephemeral error message; a work item already created is never rolled back because a Slack reply failed.

## Settings and infrastructure

- `MX_SLACK_SIGNING_SECRET` and `MX_SLACK_WORKSPACE_SLUG`, next to `MX_SLACK_BOT_TOKEN`, in the same Secrets Manager secret (`plane-infrastructure/slack`, keys `slack_signing_secret` and `slack_workspace_slug`) and ExternalSecret.
- One more `Exact` path, `/api/majelan/slack/events/`, on the public Ingress, on its own host (proposed `plane-slack.majelanx.com`) or the GitHub one (builder's call, a host per integration keeps the ALB rules readable).
- Slack app changes, by a workspace admin: add `channels:history` and `groups:history`, enable Event Subscriptions with the public URL and the bot events `reaction_added` and `app_mention`, reinstall, copy the signing secret into the secret. Then invite the app to each linked channel (`/invite @Plane`).

## Web

Project settings > Slack, visible to project admins: the linked channels with a remove button, and an "Add channel" picker listing public channels, plus the private channels that both the app and the admin are members of (`conversations.list` and `conversations.members` with the admin's Slack id from `users.lookupByEmail`, scopes already granted; cached 10 minutes; my call). The page says that the app must be invited to the channel and shows the emoji and mention usage. A channel linked to another project shows that project and cannot be linked twice.

## Documentation

- `docs/fork/slack.md` (new, reference): triggers, rules, settings, Slack app setup. `page-comments.md` keeps the DM part and points to it for the app setup.
- `docs/fork/README.md`, `upstream-patches.md`, plane-infrastructure README (secret key, Ingress path).
- The team wiki gets a short usage page.

## Left to the builder

- How to strip Slack markup and convert it to description HTML (mrkdwn subset only).
- Whether the processing task reuses the issue create serializer or calls the model plus `issue_activity` directly, as long as activity and webhooks match an item created in the app.
- The shared host or a new host for the public path.
- Rate-limit handling for `users.info` and `conversations.*` (cache users a day, as the DM code does).

## Release

One release: backend, web settings page, migration `majelan/0006_slack` (applied after the user's go), then the plane-infrastructure change (secret key, Ingress path), then the Slack app update by an admin. Until the signing secret is set, the endpoint answers 404 and nothing changes for users.
