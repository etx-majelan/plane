# GitHub integration

Plane's own GitHub integration runs in `silo`, which only the paid edition ships, so the fork carries its own. A GitHub App owned by the organization sends repository events to Plane. Plane stores each delivery, finds the work item keys it mentions, links the branches, pull requests and commits to those work items, and moves the work items through their project's states as the pull request goes through review, merge and deployment.

The code lives in `apps/api/plane/majelan/github/` (webhook, linking, automation) and `apps/web/components/majelan/github/` (Development section, Create branch dialog, project settings). [upstream-patches.md](upstream-patches.md) lists the patches to upstream files it needs, and [the spec](../superpowers/specs/2026-12-07-github-integration-design.md) records the design decisions.

## Linking work items to code

A key is a project identifier, a dash and a work item number, such as `PROJ-12`. Case does not matter (`proj-12` works), but the key must stand apart from the text around it: `feat/PROJ-12-login` works, `feat_PROJ-12` does not. Keys resolve in one workspace, `MX_GITHUB_WORKSPACE_SLUG`, and a key that matches no work item there is ignored. Work items imported from Jira also answer to their Jira key. A work item moved to another project keeps answering to its old key (`PROJ-12` still reaches it as `MOBILE-40`), so branches and pull requests named before the move keep moving it; page titles resolve keys the same way.

| Where the key is written | What it links                                   | Can move the work item |
| ------------------------ | ----------------------------------------------- | ---------------------- |
| Branch name              | The branch, and any pull request opened from it | Yes                    |
| Pull request title       | The pull request                                | Yes                    |
| Pull request description | The pull request                                | No                     |
| Commit message, on push  | The commit                                      | No                     |

Put the key of the work item a change delivers in the branch name or the pull request title. To mention a related work item without moving it, use the description or a commit message.

Links follow the pull request: editing its title or description adds or removes links, and adding a key to the title of an open pull request counts as opening it for that work item. A branch created by hand behaves like one created from Plane, as long as its name carries the key.

Pull requests opened from a fork of the repository are ignored. Repositories listed in `MX_GITHUB_LINK_ONLY_REPOSITORIES` are linked but never move a work item, which suits repositories whose pull requests are written by agents.

## State automation

Seven events can move a work item. Each project maps every event to one of its states, or to no change, and an event moves every work item linked through a branch name or a pull request title.

| Event              | When it fires                                                                                                                                     | Default mapping                    |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------- |
| Opened             | A branch carrying the key is created, a pull request is opened or reopened (drafts included), or the key is added to an open pull request's title | First state of the Started group   |
| Review requested   | A review is requested, or a draft is marked ready for review                                                                                      | No change                          |
| Changes requested  | A reviewer submits a review that asks for changes                                                                                                 | No change                          |
| Approved           | Every reviewer's latest review approves, with at least one approval; dismissed reviews do not count                                               | No change                          |
| Merged             | The pull request is merged                                                                                                                        | No change                          |
| Reached staging    | A staging deployment ships the pull request                                                                                                       | No change                          |
| Reached production | A production deployment ships the pull request                                                                                                    | First state of the Completed group |

An event a project has never saved in Project settings > GitHub keeps its default. With Plane's default states, a work item therefore goes to In Progress when its branch or pull request appears, and to Done when the change reaches production.

### Moves only go forward

A work item only moves to a state that comes after its current one. States compare by group first (Triage, Backlog, Unstarted, Started, Completed), then by their order inside the group, as listed in Project settings > States. A work item moved further by hand is never pulled back by a later event, and a cancelled work item is never touched. Events can skip states: an approval takes a work item from the review state straight to the approved state.

Two backward moves follow review rounds:

- a changes request moves a work item back from the state mapped to Approved to the state mapped to Changes requested;
- a new review request moves it back from the state mapped to Changes requested to the state mapped to Review requested.

### State lock

Once an event from Review requested onwards (Review requested, Changes requested, Approved, Merged, Reached staging, Reached production) has moved a work item, its state follows the pull request: a project member or guest who changes it by hand, in the web app or through the API, gets a 400 saying GitHub drives it (`state_id` or `state`, plus `"state_lock": ["github"]`). The web app shows that message in a toast and a line in the Development section. Project admins can still change the state, for a pull request abandoned without being closed for example. Events keep moving the work item, and so does the page status automation: automations save the state directly. Other edits that resend the current state go through.

The lock holds while the work item has a pull request linked for automation (by title or by head branch) that is not closed without merging. Closing it frees the state, and reopening it locks the state again. A work item with no such pull request, or whose pull request is still before review, stays free. The lock is the fork setting `state_lock` on the work item (`{"source": "github"}`); `plane.majelan.state_lock` holds the rule, and another automation adds its own source there. [Workflow rules](workflow-rules.md) leave a locked state alone.

### Deployments

A successful GitHub deployment counts when its environment name matches `MX_GITHUB_PRODUCTION_ENV_REGEX`, by default `(^|[-_])(production|prod)$`, or `MX_GITHUB_STAGING_ENV_REGEX`, by default `(^|[-_])staging$`, case ignored: `prod`, `eu-prod` and `api_staging` all count. Only deployments of the default branch or of a tag count, since pull request jobs create deployments too.

Plane compares each deployment with the previous one of the same repository and stage. The work items of the pull requests merged in between, and those named in the messages of the commits shipped, are marked as having reached that stage. Only the pull requests' branch-name and title links move a work item. A rollback or a redeploy of the same commit ships nothing new, and the first deployment Plane records for a repository and stage only sets the starting point.

When a repository has had no production deployment in the last 90 days, Plane assumes it does not deploy through GitHub: a merged pull request there fires Reached production as well as Merged.

## What users see

### The Development section

Every work item has a Development section after its attachments, on the full page and in the peek view. Guests do not see it. It shows:

- the pull requests, each with its state (Draft, Open, Approved, Merged, Closed), the result of its checks, its commit count and each reviewer's status. The checks result turns red only when a check the base branch requires (branch protection or ruleset) fails, and each such check shows by name, as "lint failing"; a failing optional check does not count. The result is recomputed on each check suite event and cleared when a new commit is pushed;
- the branches still present in the repository that have no pull request yet (a branch with a pull request shows as that pull request);
- the commits whose message carries the key;
- the environments the change has reached. GitHub marks a deployment successful when its job ends, which for a GitOps deployment can come before the new version runs.

### Creating a branch

Admins and members get a Create branch button in the Development section. The dialog asks for:

1. the repository: the project's repositories first, then every other repository the App is installed on;
2. the type: `feat`, `fix`, `chore`, `docs`, `refactor`, `test` or `ci`;
3. the name, prefilled as `<type>/<KEY>-<title>` with the title turned into lowercase words joined by dashes and cut to 50 characters, for example `feat/PROJ-12-export-to-csv`.

Plane creates the branch from the repository's default branch, fires Opened, and shows the command to check the branch out: `git fetch origin && git switch <branch>`.

### The comment on the pull request

Once a pull request is linked to a work item, the App comments on it with "Linked work items in Plane:" and one line per work item (key and title, linked to the work item), the ones the pull request can move first. The App edits that comment when links change, and it reads "No linked work items in Plane." once every link is gone.

## Workspace settings

Workspace settings > Integrations (admins and members) shows the GitHub organization the App is connected to and the number of repositories it reaches, or says that GitHub is not configured. Its Configure button opens Workspace settings > Automations, where admins can set one state mapping for every project ([workspace-states.md](workspace-states.md)).

## Project settings

Project admins configure the integration in Project settings > GitHub; other roles do not see the page.

- Repositories: the repositories the project works in. They come first in the Create branch dialog and restrict nothing else, since a key links from any repository the App is installed on.
- State mapping: a state for each event, or No change.

To follow reviews in the work item, give the project Started states in review order after the in-progress one (for example In review, Changes requested, Approved, Merged), then map each event to its state. Their order matters, because automation only moves forward.

## Configuration

The module is off while `MX_GITHUB_APP_ID` is unset. The API reads:

| Setting                                                         | Content                                                                          |
| --------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `MX_GITHUB_APP_ID`                                              | The GitHub App's id                                                              |
| `MX_GITHUB_APP_PRIVATE_KEY`                                     | The App's private key: the PEM file in base64, on one line                       |
| `MX_GITHUB_WEBHOOK_SECRET`                                      | The secret that signs the App's webhook deliveries                               |
| `MX_GITHUB_ORG`                                                 | The organization the App is installed in                                         |
| `MX_GITHUB_WORKSPACE_SLUG`                                      | The Plane workspace keys resolve in                                              |
| `MX_GITHUB_LINK_ONLY_REPOSITORIES`                              | Optional: comma-separated `owner/repo` names that link without moving work items |
| `MX_GITHUB_PRODUCTION_ENV_REGEX`, `MX_GITHUB_STAGING_ENV_REGEX` | Optional: the environment names that count as production and staging             |

The App needs the repository permissions Contents and Pull requests (read and write), Checks, Commit statuses, Deployments and Metadata (read), and the events Create, Delete, Push, Pull request, Pull request review, Check suite and Deployment status. Its webhook URL is `https://<Plane host>/api/majelan/github/webhook/`. Required checks are read through the GraphQL API with the same installation token. A check that reports as a commit status rather than a check run is only refreshed when a check suite event arrives for the same commit. Without Commit statuses (read), Plane works from the check runs alone, and shows no result when they all pass but GitHub's overall state is not a success.

## Operations

- The webhook, `/api/majelan/github/webhook/`, rejects unsigned deliveries, stores the others and answers 202; a Celery task processes each stored delivery. Events the integration does not use get 202 and are not stored.
- While the database is down, deliveries fail on GitHub's side. Every 15 minutes, beat asks GitHub to redeliver the failed deliveries of the last 3 days and re-runs stored deliveries that were never processed, at most twice each, so work items catch up shortly after the database comes back.
- Deliveries older than 30 days are deleted every day at 16:00 UTC.

## Limits

- Approved means every reviewer who has submitted a review approves. A requested reviewer who has not answered does not hold it back, even when branch protection still waits for them.
- When a changes request is dismissed and nobody else has reviewed, the work item stays in the changes-requested state until the next review request or approval.
- A review that only comments, and an edit of an earlier review, move nothing.
