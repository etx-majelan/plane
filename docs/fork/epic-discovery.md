# Tech discovery on epics

An epic's detail page has a Tech discovery section with a toggle. Turning it on files a work item `Discovery: <epic title>` under the epic, in the project's state named Discovery (INFRA-120), with the label Discovery. Its author is the bot user `ai-agent-plane-discovery`, and its description mentions the person who turned the toggle on, who gets the mention notification.

Plane then asks the agent `ai-agent-plane-discovery` of the [AI agents controller](https://github.com/etx-majelan/ai-agents-controller) for a draft. The agent's instructions are in [etx-majelan/ai-agent-plane](https://github.com/etx-majelan/ai-agent-plane) (`discovery/`). It gets the epic and its child items as a file, reads the team's shared memory (etx-majelan/ai-agent-memory, read-only token issued per run) and answers with an HTML draft.

When the run ends, Plane creates the item's page, titled `<KEY> Discovery: <epic title>`, owned by the bot. The key in the title makes it the item's page ([page-status.md](page-status.md)): approving it moves the item from Discovery to Todo. The page starts in Draft. Its body is the agent's draft under a line saying it is a draft to review, or nothing when the run failed, ran out of budget or time (40 minutes, then Plane cancels it), or the controller is not configured. Plane writes the page only once the run is over, so nobody edits it while the agent writes.

Turning the toggle off only records it: the item, the run and the page stay. Turning it on again never files a second item while the first one exists; it files a new one if the first was deleted.

## Configuration

| Variable             | Value                                                                                                                        |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `MX_AI_AGENTS_URL`   | the controller's base URL, `https://ai-agents-controller.majelanx.com` in production                                         |
| `MX_AI_AGENTS_TOKEN` | Plane's bearer token for the controller, whose client `plane` may only start `ai-agent-plane-discovery` and see its own runs |

Without either one, the toggle still files the item, with a blank page. plane-infrastructure sets both in production from the Secrets Manager secret `plane-infrastructure/ai-agents` and leaves them out on staging.

## How it works

The toggle state is the fork setting `epic_discovery` on the epic (`enabled`, `issue_id`, `requested_by`); the run is the setting `discovery_run` on the Discovery item (`run_id`, `started_at`, `page_id`). No migration.

Celery task `start_draft` posts the run (`POST /runs`, idempotency key `plane-discovery:<item id>`, `params.repositories` = the memory repository, the epic in `params.files["epic.md"]`), then `poll_draft` reads `GET /runs/<id>` every 30 seconds. On `succeeded`, it takes the run's result line from `GET /runs/<id>/logs`, parses the last fenced `json` block of the answer for `html`, and sanitizes it with Plane's HTML validator (nh3).

API: `GET` and `POST {"enabled": true|false}` on `/api/workspaces/<slug>/projects/<id>/epics/<epic id>/discovery/` (POST: admins and members; 404 for a work item that is not an epic).

Code: `plane/majelan/discovery.py`, `plane/majelan/app/discovery.py`, web `components/majelan/epics/discovery-panel.tsx`. Tests: `plane/tests/contract/app/majelan/test_epic_discovery.py`.
