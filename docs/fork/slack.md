# Slack

People turn a Slack message into a Plane work item with a `:ticket:` reaction or an `@Plane` mention in a thread. The work item lands in the project linked to the channel, or in the project named after the mention, and carries a link back to the thread.

- Triggers: the `:ticket:` reaction on a message, or `@Plane` inside a thread.
- Creator: the Slack user, matched to a Plane account by email, who must be a member or admin of the target project.
- One work item per message and project: a second trigger replies with the existing one.
- Every refusal or failure gets a reply only the person sees.
- Slack reaches Plane on a public path next to the GitHub webhook; the code is in `apps/api/plane/majelan/slack/`.

The app also sends direct messages for page comment mentions ([page-comments.md](page-comments.md)). Upstream's Slack integration runs in `silo`, which only the paid edition ships, so the fork carries its own. [The spec](../superpowers/specs/2026-12-11-slack-ticket-creation-design.md) records the design decisions.

## Triggers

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
- **Duplicates.** A message gives one work item per project. A second trigger replies with the existing key and link. If that work item was deleted, a new one can be created.
- **Replies.** In a linked channel the app answers in the thread with the key, title and link. Elsewhere only the person sees the answer, and the message gets a `:white_check_mark:` reaction.
- **Refusals.** No linked project, no matching account, no access to the project, a usage mistake or an error: the person gets a reply visible only to them. A work item already created is never undone because a Slack call failed.
- **Night.** Plane's database is stopped on weekday nights and weekends. The endpoint still answers Slack in time and tells the person that Plane is offline; the trigger is not stored, so they add the reaction again later. Once a delivery is stored, Slack's retries re-enqueue it if it was never processed, and a sweeper (every 15 minutes) re-enqueues stored events left unprocessed for over 5 minutes, for up to 30 days, so a broker outage or a killed worker loses nothing. If the broker is unreachable the endpoint answers 503 and Slack retries.

Admins link channels in Project settings > Slack; they can only link channels Slack lists for them (public ones, and private ones both they and the app are in), and the name shown is Slack's. The app must be a member of each linked channel (`/invite @Plane`).

## Thread Sync, Slack to Plane

A thread linked to a work item with Thread Sync on (the toggle of **Create a Work Item**) copies each human reply into a comment on that work item, once per reply. The comment is posted as the reply's author when their Plane account can comment in the project; otherwise as the user who installed the app (else the work item's creator), prefixed with `<Slack name> on Slack:`. Bot messages, edits and the thread's first message are not copied. Replies posted while the database is stopped get no offline answer; an hourly task (`majelan-slack-thread-catch-up`) reads the synced threads linked or active in the last 14 days from the last imported reply and copies what is missing.

## Plane to Slack

Work item activity is queued after Plane records it, so a Slack failure never blocks or loses the history.

- **Synced threads.** A Plane comment is posted in every thread synced with the work item, under the author's name: with their own Slack account when they connected it, else by the app with their name. State and assignee changes get a short note. Comments that came from Slack are never posted back, and Plane's own posts in a thread are never imported again as comments.
- **Project Notifications.** The project's channel gets the events its admin chose: work item created (with its card), state changed, comment created (with a **Reply** button), marked done or cancelled.
- **DMs.** People who turned on Slack DMs are told when they are mentioned in a comment or a description, assigned or unassigned, with **View Work Item** and **Reply** buttons; nobody is told about their own action. **Reply** opens a modal whose text becomes a comment, posted as the person when they can comment in the project.

## Settings

Read from the environment on every call. Slack ticket creation is off, and the events path and the settings API answer 404, unless the bot token and the signing secret are both set.

| Variable                  | Purpose                                                                          |
| ------------------------- | -------------------------------------------------------------------------------- |
| `MX_SLACK_BOT_TOKEN`      | Bot token (`xoxb-...`), shared with the page comment direct messages             |
| `MX_SLACK_SIGNING_SECRET` | Verifies that a request comes from Slack                                         |
| `MX_SLACK_WORKSPACE_SLUG` | The one Plane workspace that serves project keys, the email lookup and the links |

plane-infrastructure maps the first two from one secret (keys `slack_bot_token` and `slack_signing_secret`) and sets the slug as a plain chart value. The database connect timeout is 2 seconds (`PGCONNECT_TIMEOUT`), so the night answer fits Slack's 3 seconds.

## The events endpoint

`POST /api/majelan/slack/events/` has no authentication and no throttle, and touches no database before the signature is verified. The signature is `v0=` followed by the HMAC-SHA256 of `v0:<timestamp>:<raw body>` under the signing secret; a request older than 5 minutes or with a wrong signature gets 401. The endpoint answers Slack's URL verification, drops everything that is not a trigger, stores each delivery once by its event id, and hands it to a background task. Deliveries are deleted after 30 days.

It is served by the same public Ingress as the GitHub webhook, on the same host (`plane-github.majelanx.com`), as a second exact path.

## Setting up the Slack app

A Slack workspace admin does this, on the app that already sends the comment mention messages.

1. Bot token scopes: `chat:write`, `users:read`, `users:read.email`, `reactions:read`, `reactions:write`, `channels:read`, `groups:read`, `app_mentions:read`, `channels:history` and `groups:history`. Add whichever the app lacks.
2. Event Subscriptions: enable them, set the Request URL to `https://plane-github.majelanx.com/api/majelan/slack/events/` and subscribe to the bot events `reaction_added` and `app_mention`. Slack verifies the URL, which works only once the release is live and the signing secret is set.
3. Reinstall the app to apply the new scopes. The bot token stays the same.
4. Copy the signing secret (Basic Information) into the `slack_signing_secret` key of the secret that plane-infrastructure maps (see its README), then restart the api and worker pods.
5. Invite the app to each channel that is linked to a project.
