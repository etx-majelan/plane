# Slack

The fork's Slack app matches the official Plane Slack integration, except its AI agent: create and link work items from Slack, sync threads both ways, project notifications, personal DMs and link previews.

- Install: Workspace settings > Integrations > Slack (workspace admins); everyone can connect their own Slack account there and turn on DMs.
- Create: the **Create a Work Item** message shortcut, `/plane`, a `:ticket:` reaction or `@Plane` in a thread. **Link Work Item** attaches a thread to an existing item.
- Access: Slack users are matched to Plane accounts by email and never get more than their Plane role allows; guests create, link and edit nothing.
- Night: Plane's database is stopped on weekday nights and weekends; Slack gets an offline answer and missed thread replies are caught up hourly.
- Code: `apps/api/plane/majelan/slack/`; Slack reaches Plane on public paths next to the GitHub webhook. The app manifest is [slack-app-manifest.json](slack-app-manifest.json).

Upstream's Slack integration runs in `silo`, which only the paid edition ships, so the fork carries its own. The specs record the design: [ticket creation](../superpowers/specs/2026-12-11-slack-ticket-creation-design.md) and [parity](../superpowers/specs/2026-12-12-slack-parity-design.md). The app also sends direct messages for page comment mentions ([page-comments.md](page-comments.md)).

## Install and connections

A workspace admin installs the app from Workspace settings > Integrations > Slack (OAuth, bot scopes of the manifest); the installation's bot token is stored encrypted and used for every call, with `MX_SLACK_BOT_TOKEN` as fallback. Uninstall revokes the stored token, unless it is the same as the environment one, and removes the Project Notifications. Each member can connect their own Slack account (user scopes) so their Plane comments appear under their name in synced threads, and turn Slack DMs on or off. An OAuth failure sends the person back to the settings page, which shows the error code.

## Create a Work Item and Link Work Item

- **Create a Work Item** (message shortcut) and `/plane` open a modal: project, title, description (the message text), state, priority, assignees, labels (required: Plane refuses a work item without one, see [labels.md](labels.md)), add as work item or intake, and a Thread Sync toggle. The work item gets a `Slack thread` link and the app answers in the thread.
- **Link Work Item** (message shortcut) searches the work items the person can edit (`KEY-N` finds that item exactly), links the thread and posts the work item card. Linking does not turn Thread Sync on.
- The card shows title, key, state, priority and assignees, with **View in Plane**, **Add me to Assignees** and **Edit**. Both buttons need write access in the project and refresh the card. **Edit** goes through the same serializer as the web, so history, webhooks and notifications fire as usual.

## Reaction and mention triggers

| Trigger                                | Source of the work item                                                         |
| -------------------------------------- | ------------------------------------------------------------------------------- |
| `:ticket:` reaction on a message       | That message                                                                    |
| `@Plane [KEY] [title]` inside a thread | The thread: its first message and the replies before the mention, bots left out |

Reactions on files and in direct messages are ignored, and so are events sent by bots. A mention outside a thread creates nothing and gets a usage hint.

## Rules

- **Project.** The project linked to the channel. `@Plane KEY ...` targets project `KEY` instead, from any channel the app is in. The key is the first word after the mention, matched case-insensitively against the project identifiers of the workspace. With no link and no key, nothing is created.
- **Creator.** Plane looks up the Slack user's email and finds the active Plane account with that email, case ignored. That account must be an active member or admin of the target project; guests and non-members create nothing. Slack never widens access in Plane.
- **Title.** The text after the key in the mention, else the first non-empty line of the source with Slack markup removed, cut at 255 characters. The description holds the source messages with their authors, then a footer: `From Slack: #channel, posted by Name` with the message permalink.
- **Link.** The work item gets a link titled `Slack thread` to the message in Slack.
- **Label.** The work item gets the project's `Slack` label, else the workspace label `Slack`, created on first use.
- **Duplicates.** A message gives one work item per project. A second trigger replies with the existing key and link. If that work item was deleted, a new one can be created.
- **Replies.** In a linked channel the app answers in the thread with the key, title and link. Elsewhere only the person sees the answer, and the message gets a `:white_check_mark:` reaction.
- **Refusals.** No linked project, no matching account, no access to the project, a usage mistake or an error: the person gets a reply visible only to them. A work item already created is never undone because a Slack call failed.
- **Night.** Plane's database is stopped on weekday nights and weekends. The public endpoints still answer Slack in time and tell the person that Plane is offline (the offline answer needs `MX_SLACK_BOT_TOKEN`); a trigger, shortcut or command is not stored, so they try again later. Once a delivery is stored, Slack's retries re-enqueue it if it was never processed, and a sweeper (every 15 minutes) re-enqueues stored events left unprocessed for over 5 minutes, for up to 30 days, so a broker outage or a killed worker loses nothing. If the broker is unreachable the endpoint answers 503 and Slack retries.

Admins link channels in Project settings > Slack; they can only link channels Slack lists for them (public ones, and private ones both they and the app are in), and the name shown is Slack's. The app must be a member of each linked channel (`/invite @Plane`).

## Thread Sync, Slack to Plane

A thread linked to a work item with Thread Sync on (the toggle of **Create a Work Item**) copies each human reply into a comment on that work item, once per reply. The comment is posted as the reply's author when their Plane account can comment in the project; otherwise as the user who installed the app (else the work item's creator), prefixed with `<Slack name> on Slack:`. Bot messages, edits and the thread's first message are not copied. Replies posted while the database is stopped get no offline answer; an hourly task (`majelan-slack-thread-catch-up`) reads the synced threads linked or active in the last 14 days from the last imported reply and copies what is missing.

## Plane to Slack

Work item activity is queued after Plane records it, so a Slack failure never blocks or loses the history.

- **Synced threads.** A Plane comment is posted in every thread synced with the work item, under the author's name: with their own Slack account when they connected it, else by the app with their name. State and assignee changes get a short note. Comments that came from Slack are never posted back, and Plane's own posts in a thread are never imported again as comments.
- **Project Notifications.** The project's channel gets the events its admin chose: work item created (with its card), state changed, comment created (with a **Reply** button), marked done or cancelled.
- **DMs.** People who turned on Slack DMs are told when they are mentioned in a comment or a description, assigned or unassigned, with **View Work Item** and **Reply** buttons; nobody is told about their own action. **Reply** opens a modal whose text becomes a comment, posted as the person when they can comment in the project.

## Link previews

A Plane link to a work item, project, cycle, module or page posted in Slack is previewed when the person who shared it can read it in Plane; everyone in that conversation then sees the preview. A private page is previewed only for its owner and never shows its text. Work item previews carry the card buttons; project, cycle and module previews offer **Create Work Item** in that project.

## Settings

Workspace admins choose, per project, the channel and events of Project Notifications in Workspace settings > Integrations > Slack; they only see projects they are an admin of. Project admins link a channel to their project for reactions and mentions in Project settings > Slack.

Read from the environment on every call. The public endpoints and the settings API answer 404 unless the signing secret and the workspace slug are set; install and personal connection also need the OAuth client.

| Variable                  | Purpose                                                                          |
| ------------------------- | -------------------------------------------------------------------------------- |
| `MX_SLACK_BOT_TOKEN`      | Bot token (`xoxb-...`), shared with the page comment direct messages             |
| `MX_SLACK_SIGNING_SECRET` | Verifies that a request comes from Slack                                         |
| `MX_SLACK_WORKSPACE_SLUG` | The one Plane workspace that serves project keys, the email lookup and the links |
| `SLACK_CLIENT_ID`         | OAuth client of the app, for install and personal connection                     |
| `SLACK_CLIENT_SECRET`     | OAuth client secret                                                              |

plane-infrastructure maps the bot token, signing secret and OAuth client from one secret (keys `slack_bot_token`, `slack_signing_secret`, `slack_client_id`, `slack_client_secret`) and sets the slug as a plain chart value. The database connect timeout is 2 seconds (`PGCONNECT_TIMEOUT`), so the night answer fits Slack's 3 seconds.

## Public endpoints

| Path                               | Slack feature                             |
| ---------------------------------- | ----------------------------------------- |
| `POST /api/majelan/slack/events/`  | Event Subscriptions                       |
| `POST /api/majelan/slack/command/` | `/plane`                                  |
| `POST /api/majelan/slack/action/`  | Interactivity: shortcuts, buttons, modals |
| `POST /api/majelan/slack/options/` | Select menus with more than 100 options   |

They have no authentication and no throttle, and touch no database before the signature is verified. The signature is `v0=` followed by the HMAC-SHA256 of `v0:<timestamp>:<raw body>` under the signing secret; a request older than 5 minutes or with a wrong signature gets 401. The events endpoint answers Slack's URL verification, drops everything that is not a trigger, a thread reply or a shared link, stores each delivery once by its event id, and hands it to a background task. Deliveries are deleted after 30 days.

They are served by the same public Ingress as the GitHub webhook, on the same host (`plane-github.majelanx.com`), as exact paths. The OAuth callbacks are on the main host, under `/api/majelan/slack/{team,user}/auth/callback/`.

## Setting up the Slack app

A Slack workspace admin does this once, on the app that already sends the comment mention messages.

1. Apply [slack-app-manifest.json](slack-app-manifest.json) to the app (App Manifest page, or `apps.manifest.update` with a configuration token). It matches the live app, org-wide deployment included.
2. Copy the Client ID and Client Secret (Basic Information > App Credentials) into the `slack_client_id` and `slack_client_secret` keys of the secret plane-infrastructure maps, and the signing secret into `slack_signing_secret`; restart the api and worker pods.
3. In Plane, Workspace settings > Integrations > Slack > Install.
4. Invite the app to each channel used by a project (`/invite @Plane`).
