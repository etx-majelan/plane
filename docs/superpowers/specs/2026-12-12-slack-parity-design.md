# Design: Slack parity with Plane's official integration (INFRA-102)

Status: decisions taken by the user on 2026-12-12; delivery is autonomous.

**Decision note.** The fork's Slack app gains every feature that [docs.plane.so/integrations/slack](https://docs.plane.so/integrations/slack) describes, built the way that page describes it, except the Plane AI agent, which the user deferred to a later release. Delivered in one release (mx.17): OAuth install from Workspace settings > Integrations, personal account connection, the **Create a Work Item** and **Link Work Item** message shortcuts, the `/plane` command, two-way Thread Sync, project notifications to a channel, DM notifications, and link previews with their buttons. The in-house `:ticket:` reaction and `@Plane` thread trigger stay (user's choice). The user applies the new Slack app manifest through an app configuration token and copies the Client ID and Secret into Plane's secret; new tables are migrated at deploy (approved). One reserve: Slack messages posted in a synced thread while Plane's database is stopped (nights, weekends) reach Plane through an hourly catch-up, not live.

## Intent

INFRA-102 asks to "easily create or update a ticket on Plane from a Slack conversation" and points at the official guide. The user wants exactly that guide's features on the fork, with the original's design and no in-house variant, so that the official page can be followed as written. Upstream's code lives in `silo`, which the public repository does not ship: the fork builds it in `apps/api/plane/majelan/slack/`, next to the ticket triggers of [the 2026-12-11 design](2026-12-11-slack-ticket-creation-design.md).

## Goals (from the official guide)

1. **Install.** Workspace settings > Integrations > Slack > Configure > **Install** runs Slack's OAuth and stores the bot token for the Plane workspace. **Uninstall** removes it.
2. **Connect your personal account** (admins and members, same page): user OAuth; then messages a person posts from Plane into synced threads appear under their name. Disconnect from the same page and from profile settings.
3. **Create a Work Item** message shortcut and `/plane`: one modal with Project (required), Add as (Work Item / Intake, only when the project has Intake on), Title, Description (pre-filled with the message for the shortcut), and for a work item Labels, State, Priority, Assignees and a Thread Sync toggle; Intake keeps Title, Description, Priority. **Create** posts a confirmation in the thread.
4. **Link Work Item** message shortcut: search by title or key, **Link**; the thread gets the work item preview; comments sync when Thread Sync is on for that link.
5. **Thread Sync**, two-way: Slack replies become work item comments; Plane comments post into the thread; state and assignee changes are announced in the thread.
6. **Project Notifications**: one channel per project, set in the Slack configuration page with (+), edit (events only) and delete; events: work item created, state changed, comment created (with a **Reply** button), marked done or cancelled.
7. **DM notifications**: per-user toggle "Get notified in Slack DMs for important updates, reminders, and alerts just for you"; DMs on mention in a comment or description, assigned, unassigned; buttons **View Work Item** and **Reply**.
8. **Link previews** for work items (**View in Plane**, **Add me to Assignees**, **Edit** with **Save Changes**), projects (name, members, lead, **View in Plane**, **Create Work Item**), cycles and modules (name, project, status, duration, progress, **Create Work Item**) and pages (title, **View in Plane**).

## Non-goals

- The Plane AI agent (deferred by the user); `@Plane` keeps the in-house behaviour meanwhile.
- Work item types and their custom properties: Plane CE has no work item types, so the modal has no **Work Item Type** field.
- Several Slack workspaces per Plane workspace, Slack Connect, Enterprise Grid.
- The `SLACK_INCOMING_WEBHOOKS` "Continue to Slack" variant: the guide marks it as unconfirmed; the in-Plane channel picker with **Save** is built.

## Anti-goals

- Slack widening Plane access: every action runs as the Plane user matched to the Slack user (personal connection first, else active account by email) and checks that user's project role, exactly as the web would.
- A comment echo loop between Slack and Plane.
- Any database access before the Slack signature is verified.

## Constraints

- Slack wants an answer within 3 seconds and a `trigger_id` expires after 3 seconds: modals are opened inside the request.
- Plane's database stops on weekday nights and weekends: commands and shortcuts answer "Plane is offline" without touching it; events that cannot be stored are lost, hence the catch-up for synced threads.
- Plane web is VPN-only. Slack-to-Plane calls (events, command, interactivity, options) use exact public paths on `plane-github.majelanx.com` (plane-infrastructure Ingress); OAuth callbacks are browser redirects and stay on the private host.

## Approaches

| | Effort | Risk |
|---|---|---|
| A. Extend the in-fork Django module (chosen) | High, one module | Low: same auth, models, tasks as the web |
| B. Run a separate Slack service (Bolt) calling Plane's public API | High, new service and chart | API tokens have no roles: access checks would be re-implemented |
| C. Re-enable CE's legacy `WorkspaceIntegration`/`SlackProjectSync` | Low reuse | Its views are gone; incoming-webhook model cannot do modals or sync |

## Design decisions (builder's calls, recorded)

- **Settings**: `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET` (official names) plus the existing `MX_SLACK_SIGNING_SECRET`, `MX_SLACK_WORKSPACE_SLUG`. The bot token comes from the stored installation; `MX_SLACK_BOT_TOKEN` stays a fallback until the install is done, so production keeps working across the deploy.
- **Models** (`majelan` app, new tables only): `SlackInstallation` (workspace, team id, bot token, bot user id, installed by), `SlackUserConnection` (user, workspace, Slack user id, user token, `dm_notifications`), `SlackThreadLink` (issue, channel, thread ts, `sync`, last synced ts), `SlackProjectNotification` (project unique, channel id/name, four event booleans). Tokens are encrypted with the fork's existing secret-field helper if there is one, else Django's signing key via `cryptography.Fernet`.
- **Endpoints** under `/api/majelan/slack/`: `events/` (existing), `command/`, `action/`, `options/` (public, signed); `team/auth/` and `user/auth/` start OAuth, `team/auth/callback/`, `user/auth/callback/` finish it (session-authenticated, `state` signed and bound to the user and workspace); settings API under the workspace for installation, connection, DM toggle and project notifications.
- **Events**: subscribe `message.channels`, `message.groups`, `link_shared` in addition to `reaction_added` and `app_mention`. Only messages in a thread with a `SlackThreadLink(sync=True)` are stored; bot messages and our own posts are dropped.
- **Plane → Slack**: hook after `issue_activity` records activities (comment created, state, assignees) and after notifications are computed (mentions, assignment) to queue Slack posts. Comments created from Slack carry `external_source="slack"`, `external_id=<ts>` and are never posted back.
- **Catch-up**: an hourly task reads `conversations.replies` from the last synced ts for links active in the last 14 days and imports missing replies (idempotent by ts).
- **Web**: a Slack configuration page under Workspace settings > Integrations (install state, personal connection, DM toggle, Project Notifications table and dialog); the integrations page shows the personal-connection section to members. The existing Project settings > Slack page (channel links for `:ticket:`) stays.
- **Copy**: labels, modal fields and button texts are the guide's, verbatim.
